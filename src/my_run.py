import subprocess
import time
from datetime import datetime

TARGET_HOUR = 9
TARGET_MINUTE = 16

COMMAND = [
    "python",
    r"C:\oi_data\src\fetch_nse_option_chain.py",
    "--interval", "180",
    "--serve",
    "--serve-host", "127.0.0.1",
    "--serve-port", "8000",
    "--open-browser"
]

def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def seconds_until_target():
    now = datetime.now()
    target = now.replace(
        hour=TARGET_HOUR,
        minute=TARGET_MINUTE,
        second=0,
        microsecond=0
    )
    if now >= target:
        return 0
    return (target - now).total_seconds()

if __name__ == "__main__":
    print(f"🕒 Script started at: {now_str()}")

    wait_seconds = seconds_until_target()

    if wait_seconds > 0:
        print(f"⏳ Waiting until 09:15 AM...")
        print(f"🕒 Current time: {now_str()}")
        print(f"⏱️ Will wait {int(wait_seconds)} seconds")
        time.sleep(wait_seconds)

    print(f"🚀 Launching main script at: {now_str()}")

    subprocess.Popen(COMMAND)
