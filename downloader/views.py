from django.shortcuts import render
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
import yt_dlp
import os
import json

# 🏠 Home page
def index(request):
    return render(request, 'downloader/index.html')

# 🎥 Fetch available download formats (with thumbnail + title)
def get_download_options(request):
    url = request.GET.get("url")
    if not url:
        return JsonResponse({"error": "No URL provided"}, status=400)

    ydl_opts = {
        "quiet": True, 
        "skip_download": True, 
        "noplaylist": True,
        "extract_flat": False,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

            formats = []
            
            # Get best combined formats (video+audio)
            best_formats = ydl.extract_info(url, download=False).get('formats', [])
            
            for f in best_formats:
                if not f.get("url"):
                    continue
                    
                # Skip formats that are too low quality or problematic
                if f.get('quality') == -1 or f.get('filesize') == 0:
                    continue
                
                # Create a readable quality label
                resolution = f.get("resolution", "Unknown")
                if not resolution or resolution == "unknown":
                    height = f.get("height")
                    if height:
                        resolution = f"{height}p"
                    elif f.get("acodec") != "none" and f.get("vcodec") == "none":
                        resolution = "Audio"
                    else:
                        resolution = "Unknown"
                
                format_note = f.get("format_note", "")
                if format_note and format_note != "unknown":
                    resolution = f"{resolution} ({format_note})"
                
                # Check if format has both video and audio
                has_video = f.get("vcodec") != "none"
                has_audio = f.get("acodec") != "none"
                
                if has_video and has_audio:
                    format_type = "Video+Audio"
                    quality_color = "green"
                elif has_video and not has_audio:
                    format_type = "Video Only"
                    quality_color = "blue"
                elif not has_video and has_audio:
                    format_type = "Audio Only" 
                    quality_color = "yellow"
                else:
                    format_type = "Unknown"
                    quality_color = "gray"

                # Calculate file size
                filesize = f.get("filesize") or f.get("filesize_approx") or 0
                
                formats.append({
                    "format_id": f.get("format_id"),
                    "ext": f.get("ext"),
                    "resolution": resolution,
                    "filesize": filesize,
                    "format_note": format_note,
                    "download_url": f.get("url"),
                    "quality": resolution,
                    "url": f.get("url"),
                    "format_type": format_type,
                    "quality_color": quality_color,
                    "has_audio": has_audio,
                    "has_video": has_video,
                    "vcodec": f.get("vcodec", "none"),
                    "acodec": f.get("acodec", "none"),
                })

            # Sort formats: combined formats first, then by resolution
            formats.sort(key=lambda x: (
                0 if x["has_video"] and x["has_audio"] else 1,  # Combined formats first
                1 if "audio" in x["resolution"].lower() else 0,  # Audio-only last
                -int(x["resolution"].replace("p", "").split()[0]) if x["resolution"].replace("p", "").split()[0].isdigit() else 0
            ))

        return JsonResponse({
            "title": info.get("title", "Unknown Title"),
            "thumbnail": info.get("thumbnail"),
            "duration": info.get("duration"),
            "formats": formats
        })

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# 💾 Download selected format with merged audio
@csrf_exempt
def download_video(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request method"}, status=405)

    url = request.POST.get("url")
    format_id = request.POST.get("format_id")

    if not url:
        return JsonResponse({"error": "Missing URL"}, status=400)

    output_dir = "downloads"
    os.makedirs(output_dir, exist_ok=True)

    # Use yt-dlp to automatically handle format selection and merging
    ydl_opts = {
        "format": "bestvideo+bestaudio/best",  # This ensures we get video with audio
        "outtmpl": os.path.join(output_dir, "%(title)s.%(ext)s"),
        "merge_output_format": "mp4",
    }

    # If specific format is requested, use it but try to merge with audio
    if format_id:
        ydl_opts["format"] = f"{format_id}+bestaudio"
        ydl_opts["merge_output_format"] = "mp4"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)

            # If the file doesn't exist, try without extension
            if not os.path.exists(filename):
                filename = filename.rsplit('.', 1)[0] + '.mp4'

        with open(filename, "rb") as f:
            response = HttpResponse(f.read(), content_type="video/mp4")
            response["Content-Disposition"] = f'attachment; filename="{os.path.basename(filename)}"'
            return response

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# 🎵 Alternative: Get only audio formats
def get_audio_formats(request):
    url = request.GET.get("url")
    if not url:
        return JsonResponse({"error": "No URL provided"}, status=400)

    ydl_opts = {
        "quiet": True, 
        "skip_download": True, 
        "noplaylist": True,
        "extractaudio": True,  # Only audio formats
        "audioformat": "mp3",
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

            formats = []
            for f in info.get("formats", []):
                if f.get("acodec") != "none" and f.get("url"):
                    formats.append({
                        "format_id": f.get("format_id"),
                        "ext": f.get("ext"),
                        "quality": f.get("format_note", "Audio"),
                        "filesize": f.get("filesize") or 0,
                        "download_url": f.get("url"),
                    })

            return JsonResponse({
                "title": info.get("title", "Unknown Title"),
                "formats": formats
            })

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)