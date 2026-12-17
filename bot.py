import os
import sys
import re
import asyncio

# Fix for Windows console UnicodeEncodeError with Arabic text
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ConversationHandler, filters, ContextTypes
import yt_dlp
import database
import glob
from telegram import InputMediaPhoto

# ==========================================
# ضع التوكن الخاص بالبوت الخاص بك هنا
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
# ضع الـ ID الخاص بك هنا لكي تظهر لك لوحة التحكم كمدير أساسي (يمكنك تغييره)
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
# ==========================================

# حالات المحادثة الخاصة بلوحة التحكم
WAITING_FOR_BAN_ID, WAITING_FOR_UNBAN_ID, WAITING_FOR_BROADCAST, WAITING_FOR_PROMOTE_ID, WAITING_FOR_DEMOTE_ID = range(5)

def is_user_admin(user_id):
    return user_id == ADMIN_ID or database.is_admin(user_id)

def extract_url(text):
    """استخراج الرابط من النص المرسل"""
    regex = r"(https?://[^\s]+)"
    match = re.search(regex, text)
    return match.group(0) if match else None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """رسالة الترحيب عند بدء البوت"""
    user = update.effective_user
    database.add_user(user.id, user.username, user.first_name)
    
    if database.is_banned(user.id):
        await update.message.reply_text("عذراً، لقد تم حظرك من استخدام هذا البوت. 🚫")
        return

    await update.message.reply_text(
        "أهلاً بك! 👋\n"
        "أنا بوت لتحميل الفيديوهات من أغلب المنصات (فيسبوك، انستجرام، تيك توك، إلخ).\n"
        "فقط أرسل لي رابط الفيديو وسأقوم بتحميله وإرساله لك!"
    )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """التعامل مع الرسائل الواردة وتحميل الفيديو"""
    user = update.effective_user
    database.add_user(user.id, user.username, user.first_name)
    
    if database.is_banned(user.id):
        await update.message.reply_text("عذراً، لقد تم حظرك من استخدام هذا البوت. 🚫")
        return
        
    message_text = update.message.text
    url = extract_url(message_text)

    if not url:
        await update.message.reply_text("عذراً، لم أتمكن من العثور على رابط صالح في رسالتك. يرجى إرسال رابط صحيح.")
        return

    if 'youtube.com' in url.lower() or 'youtu.be' in url.lower():
        await update.message.reply_text("عذراً، التحميل من يوتيوب غير مدعوم في هذا البوت.")
        return

    if 'tiktok.com' in url.lower() or 'vm.tiktok.com' in url.lower():
        url = re.sub(r'/photo/(\d+)', r'/video/\1', url)
        keyboard = [
            [InlineKeyboardButton("🎬 تحميل كفيديو (أو دمج الصور)", callback_data=f"tt_vid")],
            [InlineKeyboardButton("🖼 تحميل كصور منفردة", callback_data=f"tt_img")]
        ]
        context.user_data['tiktok_url'] = url
        await update.message.reply_text(
            "رابط تيك توك مكتشف! يرجى اختيار طريقة التحميل:\n(ملاحظة: خيار الصور المنفردة مخصص للسلايدشو)",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    await process_download(update, context, url, mode='video')

async def process_download(update: Update, context: ContextTypes.DEFAULT_TYPE, url: str, mode: str = 'video'):
    user = update.effective_user
    
    if update.callback_query:
        status_message = await update.callback_query.message.edit_text("جاري جلب معلومات الفيديو والتحميل، يرجى الانتظار قليلاً... ⏳")
        chat_id = update.callback_query.message.chat_id
    else:
        status_message = await update.message.reply_text("جاري جلب معلومات الفيديو والتحميل، يرجى الانتظار قليلاً... ⏳")
        chat_id = update.message.chat_id

    message_id_to_use = update.message.message_id if update.message else update.callback_query.message.message_id

    ydl_opts = {
        'format': 'best[ext=mp4]/best',
        'outtmpl': f'%(id)s_{message_id_to_use}_{user.id}.%(ext)s',
        'quiet': True,
        'no_warnings': True,
        'noplaylist': True,
        'max_filesize': 50000000, 
    }
    
    if mode == 'images':
        ydl_opts['keepvideo'] = True
        ydl_opts['writethumbnail'] = True

    if 'tiktok.com' in url.lower():
        from tiktok_slideshow import handle_tiktok_slideshow
        try:
            handled = await handle_tiktok_slideshow(url, mode, chat_id, message_id_to_use, user.id, context, status_message)
            if handled:
                database.increment_download(user.id)
                return
        except Exception as e:
            print(f"Slideshow handler failed: {e}")
            pass # Fallback to yt-dlp

    try:
        class MyYoutubeDL(yt_dlp.YoutubeDL):
            def extract_info(self, url, download=True, ie_key=None, extra_info=None, process=True, force_generic_extractor=False):
                if isinstance(url, str):
                    import re
                    url = re.sub(r'/photo/(\d+)', r'/video/\1', url)
                return super().extract_info(url, download, ie_key, extra_info, process, force_generic_extractor)

        def download_video(video_url):
            with MyYoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(video_url, download=True)
                filename = ydl.prepare_filename(info)
                return filename

        filename = await asyncio.to_thread(download_video, url)

        if mode == 'images':
            await context.bot.edit_message_text(
                "تم التحميل! جاري رفع الصور... 🚀", 
                chat_id=chat_id, 
                message_id=status_message.message_id
            )
            
            # Find all image files
            base_pattern = filename.rsplit('.', 1)[0]
            image_files = []
            for ext in ['jpg', 'jpeg', 'png', 'webp']:
                image_files.extend(glob.glob(f"{base_pattern}*.{ext}"))
            
            if not image_files:
                await context.bot.send_message(chat_id=chat_id, text="لم يتم العثور على صور. قد يكون هذا فيديو عادي أو أن التنسيق غير مدعوم كصور.")
            elif len(image_files) == 1:
                with open(image_files[0], 'rb') as f:
                    if update.callback_query:
                        await context.bot.send_photo(chat_id=chat_id, photo=f)
                    else:
                        await update.message.reply_photo(photo=f)
            else:
                # Send images in groups of 10
                media_group = []
                opened_files = []
                for idx, img_path in enumerate(image_files):
                    f = open(img_path, 'rb')
                    opened_files.append(f)
                    media_group.append(InputMediaPhoto(f))
                    if len(media_group) == 10 or idx == len(image_files) - 1:
                        if update.callback_query:
                            await context.bot.send_media_group(chat_id=chat_id, media=media_group)
                        else:
                            await update.message.reply_media_group(media=media_group)
                        for f in opened_files:
                            f.close()
                        media_group = []
                        opened_files = []
        else:
            await context.bot.edit_message_text(
                "تم التحميل بنجاح! جاري رفع الفيديو إلى التليجرام... 🚀", 
                chat_id=chat_id, 
                message_id=status_message.message_id
            )

            with open(filename, 'rb') as video:
                if update.callback_query:
                    await context.bot.send_video(
                        chat_id=chat_id,
                        video=video, 
                        caption="تم التحميل! نتمنى لك مشاهدة ممتعة.",
                        read_timeout=300,
                        write_timeout=300,
                        connect_timeout=300
                    )
                else:
                    await update.message.reply_video(
                        video=video, 
                        caption="تم التحميل! نتمنى لك مشاهدة ممتعة.",
                        read_timeout=300,
                        write_timeout=300,
                        connect_timeout=300
                    )
        
        database.increment_download(user.id)
        
        # Cleanup all associated files
        try:
            base_pattern = filename.rsplit('.', 1)[0]
            for file_to_delete in glob.glob(f"{base_pattern}*"):
                if os.path.exists(file_to_delete):
                    os.remove(file_to_delete)
        except Exception:
            pass

    except yt_dlp.utils.DownloadError as e:
        error_msg = str(e)
        if "File is larger than max-filesize" in error_msg:
            msg = "عذراً، حجم الفيديو يتجاوز 50 ميجابايت وهو الحد الأقصى المسموح به في تليجرام للبوتات."
        else:
            msg = f"حدث خطأ أثناء التحميل. تأكد من أن الرابط صحيح ومدعوم.\n\nتفاصيل الخطأ: {error_msg[:100]}..."
            
        await context.bot.edit_message_text(
            msg, 
            chat_id=chat_id, 
            message_id=status_message.message_id
        )
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        print(tb)
        await context.bot.edit_message_text(
            f"حدث خطأ غير متوقع أثناء معالجة طلبك.\nالخطأ: {str(e)[:200]}", 
            chat_id=chat_id, 
            message_id=status_message.message_id
        )
        try:
            if 'filename' in locals() and isinstance(filename, str):
                base_pattern = filename.rsplit('.', 1)[0]
                for file_to_delete in glob.glob(f"{base_pattern}*"):
                    if os.path.exists(file_to_delete):
                        os.remove(file_to_delete)
        except:
            pass

async def tiktok_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    url = context.user_data.get('tiktok_url')
    if not url:
        await query.edit_message_text("انتهت صلاحية الجلسة، يرجى إرسال الرابط مرة أخرى.")
        return
        
    mode = 'images' if query.data == 'tt_img' else 'video'
    await process_download(update, context, url, mode)

# ==========================================
# أوامر لوحة تحكم الإدارة
# ==========================================

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not is_user_admin(user.id):
        await update.message.reply_text("عذراً، هذا الأمر مخصص للإدارة فقط.")
        return ConversationHandler.END
        
    keyboard = [
        [InlineKeyboardButton("📊 الإحصائيات", callback_data='admin_stats')],
        [InlineKeyboardButton("👥 قائمة الأعضاء", callback_data='admin_users_list_0')],
        [InlineKeyboardButton("🚫 حظر مستخدم", callback_data='admin_ban'), InlineKeyboardButton("✅ فك الحظر", callback_data='admin_unban')],
        [InlineKeyboardButton("📢 إذاعة رسالة", callback_data='admin_broadcast')]
    ]
    
    # خيارات ترقية المشرفين تظهر فقط للمدير الأساسي
    if user.id == ADMIN_ID:
        keyboard.append([InlineKeyboardButton("👑 ترقية لمشرف", callback_data='admin_promote'), InlineKeyboardButton("🔻 تنزيل مشرف", callback_data='admin_demote')])

    keyboard.append([InlineKeyboardButton("❌ إغلاق اللوحة", callback_data='admin_close')])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    if update.message:
        await update.message.reply_text("مرحباً بك في لوحة تحكم الإدارة ⚙️", reply_markup=reply_markup)
    else:
        await update.callback_query.edit_message_text("مرحباً بك في لوحة تحكم الإدارة ⚙️", reply_markup=reply_markup)
    
    return ConversationHandler.END

async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = update.effective_user
    
    if not is_user_admin(user.id):
        await query.answer("ليس لديك صلاحية.")
        return ConversationHandler.END
        
    await query.answer()
    
    if query.data == 'admin_stats':
        stats = database.get_stats()
        text = (
            "📊 **إحصائيات البوت:**\n\n"
            f"👥 عدد المستخدمين الإجمالي: {stats['total_users']}\n"
            f"📥 إجمالي التحميلات: {stats['total_downloads']}\n"
            f"👑 عدد المشرفين المساعدين: {stats.get('total_admins', 0)}"
        )
        keyboard = [[InlineKeyboardButton("⬅️ رجوع", callback_data='admin_back')]]
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
        return ConversationHandler.END
        
    elif query.data == 'admin_ban':
        keyboard = [[InlineKeyboardButton("⬅️ إلغاء", callback_data='admin_back')]]
        await query.edit_message_text("قم بإرسال الـ ID الخاص بالمستخدم الذي تريد حظره:", reply_markup=InlineKeyboardMarkup(keyboard))
        return WAITING_FOR_BAN_ID
        
    elif query.data == 'admin_unban':
        keyboard = [[InlineKeyboardButton("⬅️ إلغاء", callback_data='admin_back')]]
        await query.edit_message_text("قم بإرسال الـ ID الخاص بالمستخدم الذي تريد فك حظره:", reply_markup=InlineKeyboardMarkup(keyboard))
        return WAITING_FOR_UNBAN_ID
        
    elif query.data == 'admin_promote':
        if user.id != ADMIN_ID:
            await query.edit_message_text("هذا الخيار مخصص للمدير الأساسي فقط.")
            return ConversationHandler.END
        keyboard = [[InlineKeyboardButton("⬅️ إلغاء", callback_data='admin_back')]]
        await query.edit_message_text("قم بإرسال الـ ID الخاص بالمستخدم الذي تريد ترقيته لمشرف:", reply_markup=InlineKeyboardMarkup(keyboard))
        return WAITING_FOR_PROMOTE_ID
        
    elif query.data == 'admin_demote':
        if user.id != ADMIN_ID:
            await query.edit_message_text("هذا الخيار مخصص للمدير الأساسي فقط.")
            return ConversationHandler.END
        keyboard = [[InlineKeyboardButton("⬅️ إلغاء", callback_data='admin_back')]]
        await query.edit_message_text("قم بإرسال الـ ID الخاص بالمشرف الذي تريد سحب الإشراف منه:", reply_markup=InlineKeyboardMarkup(keyboard))
        return WAITING_FOR_DEMOTE_ID
        
    elif query.data == 'admin_broadcast':
        keyboard = [[InlineKeyboardButton("⬅️ إلغاء", callback_data='admin_back')]]
        await query.edit_message_text("قم بإرسال الرسالة (نص، صورة، فيديو) التي تريد إذاعتها للجميع:", reply_markup=InlineKeyboardMarkup(keyboard))
        return WAITING_FOR_BROADCAST
        
    elif query.data == 'admin_back':
        return await admin_panel(update, context)
        
    elif query.data == 'admin_close':
        await query.edit_message_text("تم إغلاق لوحة التحكم.")
        return ConversationHandler.END

    elif query.data.startswith('admin_users_list_'):
        page = int(query.data.split('_')[-1])
        limit = 10
        offset = page * limit
        users_list, total_count = database.get_users_page(limit, offset)
        
        keyboard = []
        for u in users_list:
            name = u[1] if u[1] else "بدون اسم"
            keyboard.append([InlineKeyboardButton(f"{name} ({u[0]})", callback_data=f'admin_user_info_{u[0]}')])
            
        nav_buttons = []
        if offset > 0:
            nav_buttons.append(InlineKeyboardButton("⬅️ السابق", callback_data=f'admin_users_list_{page-1}'))
        if offset + limit < total_count:
            nav_buttons.append(InlineKeyboardButton("التالي ➡️", callback_data=f'admin_users_list_{page+1}'))
            
        if nav_buttons:
            keyboard.append(nav_buttons)
            
        keyboard.append([InlineKeyboardButton("🔙 رجوع", callback_data='admin_back')])
        
        await query.edit_message_text(f"👥 قائمة الأعضاء (الصفحة {page+1}):\nإجمالي الأعضاء: {total_count}", reply_markup=InlineKeyboardMarkup(keyboard))
        return ConversationHandler.END

    elif query.data.startswith('admin_user_info_'):
        u_id = int(query.data.split('_')[-1])
        user_info = database.get_user(u_id)
        if not user_info:
            await query.answer("لم يتم العثور على المستخدم.")
            return ConversationHandler.END
            
        name = user_info[2] if user_info[2] else "بدون اسم"
        username = f"@{user_info[1]}" if user_info[1] else "لا يوجد"
        is_banned = "نعم 🚫" if user_info[3] else "لا ✅"
        is_admin_str = "نعم 👑" if (len(user_info) > 6 and user_info[6]) or u_id == ADMIN_ID else "لا"
        
        text = (
            f"👤 **معلومات المستخدم:**\n\n"
            f"الاسم: {name}\n"
            f"المعرف: {username}\n"
            f"الـ ID: `{u_id}`\n"
            f"مرات التحميل: {user_info[5]}\n"
            f"محظور: {is_banned}\n"
            f"مشرف: {is_admin_str}\n"
            f"تاريخ الانضمام: {user_info[4]}"
        )
        
        keyboard = []
        
        if user_info[3]: 
            keyboard.append([InlineKeyboardButton("✅ فك الحظر", callback_data=f'admin_action_unban_{u_id}')])
        else:
            keyboard.append([InlineKeyboardButton("🚫 حظر", callback_data=f'admin_action_ban_{u_id}')])
            
        if user.id == ADMIN_ID and u_id != ADMIN_ID:
            if len(user_info) > 6 and user_info[6]: 
                keyboard.append([InlineKeyboardButton("🔻 تنزيل من الإشراف", callback_data=f'admin_action_demote_{u_id}')])
            else:
                keyboard.append([InlineKeyboardButton("👑 ترقية لمشرف", callback_data=f'admin_action_promote_{u_id}')])
                
        keyboard.append([InlineKeyboardButton("🔙 رجوع للقائمة", callback_data='admin_users_list_0')])
        
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')
        return ConversationHandler.END

    elif query.data.startswith('admin_action_'):
        parts = query.data.split('_')
        action = parts[2]
        target_id = int(parts[3])
        
        if action == 'ban':
            database.ban_user(target_id)
            await query.answer("تم حظر المستخدم 🚫")
        elif action == 'unban':
            database.unban_user(target_id)
            await query.answer("تم فك حظر المستخدم ✅")
        elif action == 'promote' and user.id == ADMIN_ID:
            database.promote_admin(target_id)
            await query.answer("تمت ترقية المستخدم 👑")
        elif action == 'demote' and user.id == ADMIN_ID:
            database.demote_admin(target_id)
            await query.answer("تم سحب الإشراف 🔻")
            
        # Refresh the user info page
        query.data = f'admin_user_info_{target_id}'
        return await admin_callback(update, context)

async def receive_ban_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id_text = update.message.text
    try:
        user_id = int(user_id_text)
        if database.ban_user(user_id):
            await update.message.reply_text(f"تم حظر المستخدم {user_id} بنجاح. ✅")
        else:
            await update.message.reply_text("المستخدم غير موجود في قاعدة البيانات أو لم يتم تحديث حالته.")
    except ValueError:
        await update.message.reply_text("يرجى إرسال ID صحيح (أرقام فقط).")
    
    await admin_panel(update, context)
    return ConversationHandler.END

async def receive_unban_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id_text = update.message.text
    try:
        user_id = int(user_id_text)
        if database.unban_user(user_id):
            await update.message.reply_text(f"تم فك حظر المستخدم {user_id} بنجاح. ✅")
        else:
            await update.message.reply_text("المستخدم غير موجود في قاعدة البيانات أو لم يتم تحديث حالته.")
    except ValueError:
        await update.message.reply_text("يرجى إرسال ID صحيح (أرقام فقط).")
        
    await admin_panel(update, context)
    return ConversationHandler.END

async def receive_promote_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id_text = update.message.text
    try:
        user_id = int(user_id_text)
        if database.promote_admin(user_id):
            await update.message.reply_text(f"تم ترقية المستخدم {user_id} ليكون مشرفاً بنجاح. 👑")
        else:
            await update.message.reply_text("المستخدم غير موجود في قاعدة البيانات.")
    except ValueError:
        await update.message.reply_text("يرجى إرسال ID صحيح (أرقام فقط).")
        
    await admin_panel(update, context)
    return ConversationHandler.END

async def receive_demote_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id_text = update.message.text
    try:
        user_id = int(user_id_text)
        if database.demote_admin(user_id):
            await update.message.reply_text(f"تم سحب الإشراف من المستخدم {user_id} بنجاح. 🔻")
        else:
            await update.message.reply_text("المستخدم غير موجود في قاعدة البيانات.")
    except ValueError:
        await update.message.reply_text("يرجى إرسال ID صحيح (أرقام فقط).")
        
    await admin_panel(update, context)
    return ConversationHandler.END

async def receive_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    users = database.get_all_users()
    total_users = len(users)
    success = 0
    failed = 0
    
    status_message = await update.message.reply_text(
        f"جاري إرسال الرسالة لـ {total_users} مستخدم... ⏳\n\n"
        f"نجح: {success} ✅\n"
        f"فشل: {failed} ❌"
    )
    
    for i, u_id in enumerate(users):
        try:
            await update.message.copy(u_id)
            success += 1
        except Exception:
            failed += 1
            
        if (i + 1) % 20 == 0 or (i + 1) == total_users:
            try:
                await status_message.edit_text(
                    f"جاري الإذاعة... ⏳\n\n"
                    f"التقدم: {i+1} / {total_users}\n"
                    f"نجح: {success} ✅\n"
                    f"فشل: {failed} ❌"
                )
            except Exception:
                pass
                
        await asyncio.sleep(0.05)
            
    await status_message.edit_text(
        f"✅ تمت الإذاعة بنجاح!\n\n"
        f"📊 **إحصائيات الإذاعة:**\n"
        f"👥 إجمالي الأعضاء المستهدفين: {total_users}\n"
        f"✅ استلموا الرسالة (لم يحظروا البوت): {success}\n"
        f"❌ فشل الإرسال (حظروا البوت أو حساب محذوف): {failed}"
    )
    await admin_panel(update, context)
    return ConversationHandler.END


def build_application():
    application = Application.builder().token(BOT_TOKEN).build()

    admin_conv = ConversationHandler(
        entry_points=[
            CommandHandler("admin", admin_panel),
            CallbackQueryHandler(admin_callback, pattern='^admin_')
        ],
        states={
            WAITING_FOR_BAN_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_ban_id)],
            WAITING_FOR_UNBAN_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_unban_id)],
            WAITING_FOR_PROMOTE_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_promote_id)],
            WAITING_FOR_DEMOTE_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_demote_id)],
            WAITING_FOR_BROADCAST: [MessageHandler(filters.ALL & ~filters.COMMAND, receive_broadcast)]
        },
        fallbacks=[CommandHandler("admin", admin_panel)],
        allow_reentry=True
    )

    application.add_handler(admin_conv)
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CallbackQueryHandler(tiktok_callback, pattern='^tt_'))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    return application


def main():
    database.init_db()

    if not BOT_TOKEN:
        print("BOT_TOKEN is not set")
        return

    application = build_application()
    print("البوت يعمل الآن... اضغط Ctrl+C للإيقاف.")
    application.run_polling()

if __name__ == '__main__':
    main()
