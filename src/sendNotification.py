import subprocess
import urllib.parse
import os

BOT_TOKEN = "8549514895:AAHBkYOUsfYEAjTNYScFlzdQH9TpCTZ8t2o"  # recommended
CHAT_ID = 665225413                 # your confirmed chat id

def send_telegram_message(message: str):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    encoded_message = urllib.parse.quote(message)

    curl_command = [
        "curl",
        "-s",
        "-X", "POST",
        url,
        "-d", f"chat_id={CHAT_ID}",
        "-d", f"text={encoded_message}"
    ]

    result = subprocess.run(
        curl_command,
        capture_output=True,
        text=True
    )

    return result.stdout


# Optional: allow manual testing
if __name__ == "__main__":
    telegram_message = (
    f"timestamp: timestamp\n"
    f"underlying: underlying\n"
    f"sumCEchange: total_ce\n"
    f"sumPEchange: total_pe\n\n"
    f"signal: signal"
)
    send_telegram_message(telegram_message)