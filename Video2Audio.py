import os
import sys
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import freeze_support

# Supported video extensions
VIDEO_EXTENSIONS = ('.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v')

def get_ffmpeg_path():
    """Locates the bundled ffmpeg.exe inside the PyInstaller temp folder."""
    if hasattr(sys, '_MEIPASS'):
        # This is the path PyInstaller uses for temporary files
        return os.path.join(sys._MEIPASS, 'ffmpeg.exe')
    return 'ffmpeg' # Fallback to system path if running as .py

def convert_task(args):
    input_path, audio_format, ffmpeg_exe = args
    file_base = os.path.splitext(input_path)[0]
    output_path = f"{file_base}.{audio_format}"

    if os.path.exists(output_path):
        return f"⏭️  Skipped: {os.path.basename(input_path)}"

    try:
        cmd = [
            ffmpeg_exe,
            '-y', '-hide_banner', '-loglevel', 'error',
            '-hwaccel', 'auto',
            '-i', input_path,
            '-vn',
        ]
        if audio_format == 'mp3':
            cmd += ['-acodec', 'libmp3lame', '-q:a', '2']
        else:
            cmd += ['-acodec', 'pcm_s16le']
        
        cmd.append(output_path)
        subprocess.run(cmd, check=True)
        return f"✅ Converted: {os.path.basename(input_path)}"
    except Exception as e:
        return f"❌ Error on {os.path.basename(input_path)}: {str(e)}"

def get_all_videos(root_dir):
    paths = []
    for root, _, files in os.walk(root_dir):
        for file in files:
            if file.lower().endswith(VIDEO_EXTENSIONS):
                paths.append(os.path.join(root, file))
    return paths

def main():
    # Required for multi-processing in compiled .exe
    freeze_support()
    
    print("=== HIGH-SPEED AUDIO EXTRACTOR (EXE VERSION) ===")
    ffmpeg_exe = get_ffmpeg_path()
    
    raw_path = input("1. Drag & Drop folder here: ").strip().replace('"', '')
    if not os.path.isdir(raw_path):
        print("Invalid folder.")
        return

    fmt = input("2. Format (mp3/wav) [default: mp3]: ").strip().lower() or 'mp3'

    video_files = get_all_videos(raw_path)
    if not video_files:
        print("No videos found.")
        return

    print(f"--- Processing {len(video_files)} files using GPU/Multi-core...")
    
    start_time = time.time()
    tasks = [(f, fmt, ffmpeg_exe) for f in video_files]

    with ProcessPoolExecutor() as executor:
        results = list(executor.map(convert_task, tasks))

    print("\n--- Summary ---")
    for r in results: print(r)
    print(f"\n✨ Done in {time.time() - start_time:.2f}s")
    input("\nPress Enter to exit...")

if __name__ == "__main__":
    main()
  
#pip install pyinstaller  
# pyinstaller --onefile --add-binary "ffmpeg.exe;." --name "VideoToAudioConverter" Video2Audio.py