from django.shortcuts import render
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
import yt_dlp
import os
import json

# 🏠 Home page
def index(request):
    return render(request, 'downloader/index.html')

# 🎥 Fetch available download formats (with thumbnail + title + languages)
def get_download_options(request):
    url = request.GET.get("url")
    if not url:
        return JsonResponse({"error": "No URL provided"}, status=400)

    ydl_opts = {
        "quiet": True, 
        "skip_download": True, 
        "noplaylist": True,
        "extract_flat": False,
        "listformats": False,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

            formats = []
            audio_tracks = []
            
            # Get all available formats
            best_formats = ydl.extract_info(url, download=False).get('formats', [])
            
            # Extract available audio languages from formats
            language_map = {}
            for f in best_formats:
                if f.get("acodec") != "none" and f.get("url"):
                    # Get language information
                    language = f.get("language") or "unknown"
                    language_name = get_language_name(language)
                    
                    if language not in language_map:
                        language_map[language] = {
                            "code": language,
                            "name": language_name,
                            "formats": []
                        }
                    
                    filesize = f.get("filesize") or f.get("filesize_approx") or 0
                    if filesize > 0:
                        language_map[language]["formats"].append({
                            "format_id": f.get("format_id"),
                            "ext": f.get("ext"),
                            "quality": f.get("format_note", "Audio"),
                            "filesize": filesize,
                            "filesize_mb": round(filesize / (1024 * 1024), 2),
                            "download_url": f.get("url"),
                            "vcodec": f.get("vcodec", "none"),
                            "acodec": f.get("acodec", "none"),
                        })
            
            # Convert language map to list for response
            for lang_code, lang_data in language_map.items():
                audio_tracks.append({
                    "language_code": lang_code,
                    "language_name": lang_data["name"],
                    "formats": lang_data["formats"]
                })
            
            # Process all formats for video+audio combinations
            for f in best_formats:
                if not f.get("url"):
                    continue
                    
                # Skip formats with unknown file sizes or problematic formats
                filesize = f.get("filesize") or f.get("filesize_approx") or 0
                if filesize == 0 or filesize is None:
                    continue
                
                # Skip storyboard formats (usually low quality thumbnails)
                if f.get('format_note') == 'storyboard' or 'storyboard' in str(f.get('format_id', '')).lower():
                    continue
                
                # Skip formats with very small file sizes (likely incomplete)
                if filesize < 100000:  # Less than 100KB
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
                if format_note and format_note != "unknown" and format_note != "tiny":
                    resolution = f"{resolution} ({format_note})"
                
                # Get language information
                language = f.get("language") or "unknown"
                language_name = get_language_name(language)
                
                # Check if format has both video and audio
                has_video = f.get("vcodec") != "none"
                has_audio = f.get("acodec") != "none"
                
                if has_video and has_audio:
                    format_type = "Complete"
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

                # Convert filesize to MB for display
                filesize_mb = round(filesize / (1024 * 1024), 2)
                
                formats.append({
                    "format_id": f.get("format_id"),
                    "ext": f.get("ext"),
                    "resolution": resolution,
                    "filesize": filesize,
                    "filesize_mb": filesize_mb,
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
                    "language": language,
                    "language_name": language_name,
                })

            # Sort formats: combined formats first, then by resolution (highest first)
            formats.sort(key=lambda x: (
                0 if x["has_video"] and x["has_audio"] else 
                1 if x["has_video"] and not x["has_audio"] else 2,  # Complete > Video Only > Audio Only
                -int(x["resolution"].replace("p", "").split()[0]) if x["resolution"].replace("p", "").split()[0].isdigit() else 0,
                -x["filesize"]  # Larger files first (usually better quality)
            ))

        return JsonResponse({
            "title": info.get("title", "Unknown Title"),
            "thumbnail": info.get("thumbnail"),
            "duration": info.get("duration"),
            "formats": formats,
            "audio_tracks": audio_tracks,  # Available audio languages
            "languages_available": len(audio_tracks) > 1  # Flag for multiple languages
        })

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# 💾 Download selected format with option for specific audio language
@csrf_exempt
def download_video(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request method"}, status=405)

    url = request.POST.get("url")
    format_id = request.POST.get("format_id")
    audio_language = request.POST.get("audio_language")  # New: specific audio language
    download_type = request.POST.get("download_type", "video")  # video or audio_only

    if not url:
        return JsonResponse({"error": "Missing URL"}, status=400)

    output_dir = "downloads"
    os.makedirs(output_dir, exist_ok=True)

    ydl_opts = {
        "outtmpl": os.path.join(output_dir, "%(title)s.%(ext)s"),
        "merge_output_format": "mp4",
    }

    # Handle different download types
    if download_type == "audio_only":
        # Download only audio
        ydl_opts.update({
            "format": "bestaudio/best",
            "postprocessors": [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
        })
    else:
        # Download video with audio
        if audio_language and audio_language != "default":
            # Specific language requested - use complex format selection
            ydl_opts["format"] = f"bestvideo+bestaudio[language={audio_language}]/bestvideo+bestaudio/best"
        elif format_id:
            # Specific format requested
            ydl_opts["format"] = f"{format_id}+bestaudio"
        else:
            # Default: best quality with any audio
            ydl_opts["format"] = "bestvideo+bestaudio/best"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            
            # Determine the actual downloaded filename
            if download_type == "audio_only":
                filename = ydl.prepare_filename(info).rsplit('.', 1)[0] + '.mp3'
            else:
                filename = ydl.prepare_filename(info)
                # If the file doesn't exist, try without extension
                if not os.path.exists(filename):
                    filename = filename.rsplit('.', 1)[0] + '.mp4'

        with open(filename, "rb") as f:
            if download_type == "audio_only":
                content_type = "audio/mpeg"
            else:
                content_type = "video/mp4"
                
            response = HttpResponse(f.read(), content_type=content_type)
            response["Content-Disposition"] = f'attachment; filename="{os.path.basename(filename)}"'
            return response

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# 🎵 Get only audio formats with language support
def get_audio_formats(request):
    url = request.GET.get("url")
    if not url:
        return JsonResponse({"error": "No URL provided"}, status=400)

    ydl_opts = {
        "quiet": True, 
        "skip_download": True, 
        "noplaylist": True,
        "extractaudio": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

            formats = []
            languages = set()
            
            for f in info.get("formats", []):
                if f.get("acodec") != "none" and f.get("url"):
                    filesize = f.get("filesize") or f.get("filesize_approx") or 0
                    if filesize > 0:
                        language = f.get("language") or "unknown"
                        language_name = get_language_name(language)
                        languages.add(language_name)
                        
                        formats.append({
                            "format_id": f.get("format_id"),
                            "ext": f.get("ext"),
                            "quality": f.get("format_note", "Audio"),
                            "filesize": filesize,
                            "filesize_mb": round(filesize / (1024 * 1024), 2),
                            "download_url": f.get("url"),
                            "language": language,
                            "language_name": language_name,
                        })

            return JsonResponse({
                "title": info.get("title", "Unknown Title"),
                "formats": formats,
                "available_languages": list(languages)
            })

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# 🌐 Get available audio languages for a video
def get_audio_languages(request):
    url = request.GET.get("url")
    if not url:
        return JsonResponse({"error": "No URL provided"}, status=400)

    ydl_opts = {
        "quiet": True, 
        "skip_download": True, 
        "noplaylist": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            
            languages = {}
            for f in info.get("formats", []):
                if f.get("acodec") != "none":
                    lang_code = f.get("language") or "unknown"
                    if lang_code not in languages:
                        languages[lang_code] = {
                            "code": lang_code,
                            "name": get_language_name(lang_code),
                            "count": 0
                        }
                    languages[lang_code]["count"] += 1

            # Convert to list and sort by count
            language_list = [{"code": lang["code"], "name": lang["name"], "count": lang["count"]} 
                           for lang in languages.values()]
            language_list.sort(key=lambda x: x["count"], reverse=True)

            return JsonResponse({
                "languages": language_list,
                "total_languages": len(language_list)
            })

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


# 🔤 Enhanced helper function with comprehensive global languages
def get_language_name(language_code):
    language_names = {
        # Most widely spoken (1B+)
        "en": "English",
        "zh": "Chinese",
        "zh-Hans": "Chinese (Simplified)",
        "zh-Hant": "Chinese (Traditional)",
        "hi": "Hindi",
        "es": "Spanish",
        "fr": "French",
        "ar": "Arabic",
        "bn": "Bengali",
        "pt": "Portuguese",
        "ru": "Russian",
        
        # Major European languages
        "de": "German",
        "it": "Italian",
        "nl": "Dutch",
        "pl": "Polish",
        "uk": "Ukrainian",
        "cs": "Czech",
        "el": "Greek",
        "hu": "Hungarian",
        "ro": "Romanian",
        "sv": "Swedish",
        "da": "Danish",
        "fi": "Finnish",
        "no": "Norwegian",
        "bg": "Bulgarian",
        "hr": "Croatian",
        "sr": "Serbian",
        "sk": "Slovak",
        "sl": "Slovenian",
        "lt": "Lithuanian",
        "lv": "Latvian",
        "et": "Estonian",
        "mt": "Maltese",
        "ga": "Irish",
        "is": "Icelandic",
        
        # Middle Eastern & African
        "he": "Hebrew",
        "fa": "Persian (Farsi)",
        "tr": "Turkish",
        "ur": "Urdu",
        "sw": "Swahili",
        "am": "Amharic",
        "ha": "Hausa",
        "yo": "Yoruba",
        "ig": "Igbo",
        "so": "Somali",
        "zu": "Zulu",
        "xh": "Xhosa",
        "af": "Afrikaans",
        "ps": "Pashto",
        "ku": "Kurdish",
        
        # South Asian
        "ta": "Tamil",
        "te": "Telugu",
        "mr": "Marathi",
        "gu": "Gujarati",
        "kn": "Kannada",
        "ml": "Malayalam",
        "pa": "Punjabi",
        "or": "Odia",
        "as": "Assamese",
        "mai": "Maithili",
        "ne": "Nepali",
        "si": "Sinhala",
        "my": "Burmese",
        "km": "Khmer",
        "lo": "Lao",
        
        # East Asian
        "ja": "Japanese",
        "ko": "Korean",
        "vi": "Vietnamese",
        "th": "Thai",
        
        # Southeast Asian
        "id": "Indonesian",
        "ms": "Malay",
        "fil": "Filipino",
        "jv": "Javanese",
        "su": "Sundanese",
        
        # Central Asian & Caucasian
        "ka": "Georgian",
        "hy": "Armenian",
        "az": "Azerbaijani",
        "kk": "Kazakh",
        "uz": "Uzbek",
        "ky": "Kyrgyz",
        "tg": "Tajik",
        "tk": "Turkmen",
        "mn": "Mongolian",
        
        # Indigenous & Regional
        "haw": "Hawaiian",
        "mi": "Māori",
        "sm": "Samoan",
        "fj": "Fijian",
        "to": "Tongan",
        
        # Other important languages
        "eo": "Esperanto",
        "la": "Latin",
        "jbo": "Lojban",
        
        # Fallbacks
        "unknown": "Unknown",
        "None": "Unknown",
        "": "Unknown",
        "none": "Unknown",
        "null": "Unknown",
    }
    
    # Handle cases where language_code might be None or empty
    if not language_code or language_code.lower() in ["none", "null", ""]:
        return "Unknown"
    
    # Clean the language code (sometimes it comes with country codes like en-US)
    lang_clean = language_code.split('-')[0].split('_')[0].lower()
    
    # Return the language name if found, otherwise return the original code formatted nicely
    return language_names.get(lang_clean, language_code.title())