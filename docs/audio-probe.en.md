# X6200 live decoding and offline audio checks

## Live reception in the dashboard

Connect the radio. Select a verified radio input on the recording tab and leave recording disarmed. On the audio decoding tab, choose CW and match tone and speed, or tune the radio in USB mode and select FT8 and a trusted WSJT-X jt9.exe. Start decoding. The peak meter shows digital audio in dBFS. Rates other than 12 kHz require SciPy.

CW runs in memory. FT8 captures a complete slot from the next UTC 15-second boundary. Each slot uses a local temporary WAV for jt9, deleted on normal completion. Allow 15–30 seconds plus processing time for the first result. Retuning, mode changes, scans and disconnection stop decoding. Messages stay in this view and do not populate the map automatically.

## 1. List inputs

Run `python -m app.audio_probe` from the project root. The tool lists Windows input names and any discoverable jt9 executable. It does not record audio or control the radio. Device numbers can change after reconnection and long names may be truncated.

This check found USB Audio Device, Steam Streaming Microphone and Sonic Studio Virtual Mixer. The USB audio device has VID/PID 0D8C/0012. Its name alone cannot confirm a connection to the receiver. The dashboard has FT8 tuning presets and plots sequential signal strength samples. No raw I/Q stream was found in the project. The interface, sample rate and data format still need verification.

## 2. Validate an existing file

Use a mono 12000 Hz, 16-bit PCM WAV aligned to the start of a UTC 15-second slot. The tool accepts 12–15 seconds and pads a temporary copy with trailing silence to 15 seconds for decoding. It cannot recover missing signal. Validation only checks format and data integrity.

```powershell
# Validate an existing file only
python -m app.audio_probe --check .\sample.wav
```

## 3. Run the external decoder

Replace the example path with your trusted WSJT-X installation path. The tool runs jt9 with -8 in a temporary directory with a 60-second timeout and displays decoder output directly. The temporary file has the fixed name 000101_000000.wav, so the displayed time cannot establish reception time. Exit code 0 does not guarantee a valid message.

```powershell
# Specify a trusted local executable
python -m app.audio_probe .\sample.wav --jt9 "C:\WSJT\wsjtx\bin\jt9.exe"
```

No jt9 or recorded sample was found on this system during the check. Synthetic WAV files and a mock process verified validation and argument handling. Actual decoding, version compatibility and the audio source remain unverified.
