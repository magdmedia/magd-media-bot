import urllib.request
import json
import urllib.parse
import os
import asyncio

async def handle_tiktok_slideshow(url, mode, chat_id, message_id_to_use, user_id, context, status_message):
    api_url = "https://www.tikwm.com/api/?url=" + urllib.parse.quote(url) + "&hd=1"
    
    def fetch_data():
        req = urllib.request.Request(api_url, headers={'User-Agent': 'Mozilla/5.0'})
        try:
            with urllib.request.urlopen(req) as res:
                response = json.loads(res.read().decode())
                if response.get('code') == 0 and 'images' in response.get('data', {}):
                    return response['data']
        except Exception:
            pass
        return None

    data = await asyncio.to_thread(fetch_data)
    
    if not data or 'images' not in data:
        return False # Fallback to yt-dlp

    # It's a slideshow!
    images = data['images']
    audio_url = data.get('play') or data.get('music')
    base_name = f"tiktok_{message_id_to_use}_{user_id}"
    
    def download_files():
        # Download images
        image_files = []
        for i, img_url in enumerate(images):
            img_path = f"{base_name}_{i}.jpg"
            req = urllib.request.Request(img_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req) as response, open(img_path, 'wb') as out_file:
                out_file.write(response.read())
            image_files.append(img_path)
            
        # Download audio
        audio_path = f"{base_name}.m4a"
        if audio_url:
            req = urllib.request.Request(audio_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req) as response, open(audio_path, 'wb') as out_file:
                out_file.write(response.read())
                
        return image_files, audio_path

    await context.bot.edit_message_text(
        "تم اكتشاف سلايدشو! جاري تحميل المحتوى... 🚀", 
        chat_id=chat_id, 
        message_id=status_message.message_id
    )
    
    image_files, audio_path = await asyncio.to_thread(download_files)
    
    # Send accordingly
    from telegram import InputMediaPhoto
    if mode == 'images':
        if len(image_files) == 1:
            with open(image_files[0], 'rb') as f:
                await context.bot.send_photo(chat_id=chat_id, photo=f)
        else:
            media_group = []
            opened_files = []
            for idx, img_path in enumerate(image_files):
                f = open(img_path, 'rb')
                opened_files.append(f)
                media_group.append(InputMediaPhoto(f))
                if len(media_group) == 10 or idx == len(image_files) - 1:
                    await context.bot.send_media_group(chat_id=chat_id, media=media_group)
                    for f in opened_files:
                        f.close()
                    media_group = []
                    opened_files = []
    else:
        # Merge to video
        await context.bot.edit_message_text(
            "جاري دمج الصور في فيديو، قد يستغرق هذا بضع ثوانٍ... ⏳", 
            chat_id=chat_id, 
            message_id=status_message.message_id
        )
        # Create a simple video by looping the first image with the audio
        # or concatenate them
        merged_filename = f"{base_name}_merged.mp4"
        import subprocess
        
        # We will loop the first image with the audio track for simplicity, as ffmpeg complex filter for multiple images is very long
        # But wait, users want to see all images in a slideshow video!
        # FFmpeg concat demuxer:
        concat_file = f"{base_name}_concat.txt"
        
        # Calculate duration per image (let's say 2.5 seconds each)
        with open(concat_file, 'w') as f:
            for img in image_files:
                f.write(f"file '{img}'\n")
                f.write("duration 2.5\n")
            # Repeat last image just to be safe
            f.write(f"file '{image_files[-1]}'\n")
            
        cmd = [
            'ffmpeg', '-y', '-f', 'concat', '-safe', '0', '-i', concat_file,
            '-i', audio_path, '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
            '-c:a', 'aac', '-shortest', merged_filename
        ]
        
        process = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        await process.communicate()
        
        if os.path.exists(merged_filename):
            with open(merged_filename, 'rb') as video:
                await context.bot.send_video(
                    chat_id=chat_id,
                    video=video, 
                    caption="تم التحميل كفيديو! نتمنى لك مشاهدة ممتعة.",
                    read_timeout=300,
                    write_timeout=300,
                    connect_timeout=300
                )
    
    # Cleanup
    try:
        import glob
        for f in glob.glob(f"{base_name}*"):
            if os.path.exists(f):
                os.remove(f)
    except Exception:
        pass
        
    return True
