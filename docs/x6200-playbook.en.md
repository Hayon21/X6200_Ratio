# Xiegu X6200 everyday listening and operating guide

[中文版](./x6200-playbook.zh.md) · [Dashboard manual](./dashboard.en.md)

**Try 7.074 MHz in USB mode this evening.** Connect an HF antenna, set the radio clock accurately, open `APP → FT8 DECODER` and wait a few minutes for call signs. For voice, switch to LSB and tune slowly across 7.100–7.200 MHz. During the day, start with FT8 on 14.074 MHz.

## 1. Ten ways to use the radio

| Activity | First experiment | Difficulty |
|---|---|---|
| Shortwave listening | Log stations and languages at different times | Easy |
| SSB voice | Fine-tune speech and log call signs and fading | Easy |
| FT8 | Collect call signs and grid locators to explore propagation | Easy |
| FM broadcast | Scan, listen and save local stations | Easy |
| CW Morse code | Copy call signs by ear and check with a decoder | Moderate |
| SSTV | Decode pictures from received audio | Moderate |
| Antenna experiments | Compare noise, signal levels and decode counts | Moderate |
| Parks on the Air | Set up in a park and log reception and contacts | Moderate |
| QRP | Track the longest contact at low power | Advanced |
| SDR development | Implement spectrum analysis, filtering and demodulation | Advanced |

Use the frequencies below as listening starting points. Before transmitting, check local requirements, operator and station licensing, and permitted bands and modes.

## 2. Listening frequency reference

Times are approximate and local. Propagation depends on location, season, antenna and ionospheric conditions. USB in this table means upper sideband.

| Frequency (MHz) | Mode | Activity | When to try |
|---|---|---|---|
| 3.500–3.900 | LSB/CW | 80 m amateur | Late night |
| 7.000–7.050 | CW | Morse code | Evening and night |
| 7.074 | USB | FT8 | Night |
| 7.100–7.200 | LSB | Amateur voice | Night |
| 9.400–9.900 | AM | International broadcast | Evening |
| 11.600–12.100 | AM | International broadcast | Afternoon and evening |
| 14.074 | USB | FT8 | Day |
| 14.150–14.350 | USB | DX voice | Day |
| 14.230 | USB | SSTV pictures | Daytime, weekends |
| 15.100–15.800 | AM | International broadcast | Day |
| 21.074 | USB | FT8 | Day |
| 28.074 | USB | FT8 propagation | Day |
| 50.313 | USB | 6 m FT8 | Band openings |
| 88–108 | WFM | FM broadcast | Any time |

## 3. Five hands-on projects

### 3.1 Explore distant stations with FT8

1. Connect an HF antenna. Choose 7.074 MHz at night or 14.074 MHz by day. Use USB for both.
2. Set the radio clock accurately and open `APP → FT8 DECODER`. The dashboard FT8 presets help tune the radio.
3. Stay on frequency for several minutes. Log UTC, SNR, call signs and any grid locators. Repeat at the same time the next day with a different antenna.

The following fictional decodes illustrate the format. Grids help estimate distance. FT8 SNR and the dashboard's S9-relative readings use different references.

```text
UTC       SNR     Message
12:15:00  -12     CQ JA1ABC PM95
12:15:15  -08     CQ VK2XYZ QF56
12:15:30  -19     CQ DL1ABC JO62
12:15:45  -05     CQ BH1ABC OM89
```

[Built-in FT8 decoder, X6200 manual, PDF page 26](https://radioddity.s3.amazonaws.com/Xiegu_X6200_Manual_20240422.pdf#page=26)

### 3.2 Listen to 40 m voice in the evening

Select LSB and search 7.100–7.200 MHz in 1 kHz steps. Start with a 2.4–2.8 kHz filter, slow AGC and NR off. Stop scanning and double-click a candidate to listen. Fine-tune in 100, 50 or 10 Hz steps. Compare speech clarity with NR enabled and save useful frequencies.

### 3.3 Receive SSTV pictures

Try monitoring 14.230 MHz USB on a weekend afternoon. Select the X6200 USB receive audio as the input in MMSSTV or QSSTV. Stay tuned for a complete image transmission.

**Receive path**　Distant station → HF propagation → X6200 → USB audio → SSTV decoder → Picture

### 3.4 Compare antennas

Choose two antennas from a whip, long wire, inverted V, upright V, end-fed half-wave (EFHW), ground plane or magnetic loop. Keep location, frequency, bandwidth, gain, preamp and attenuation fixed. Alternate A, B and A over a short period. Export separate CSV files and use 打开历史 and 导入对比 to compare them.

**Illustrative data.** Both readings are relative to S9. Subtract nearby noise from the target reading to estimate how clearly it stands out. Also compare FT8 decode counts over equal intervals.

| Antenna | Noise (dB) | Target (dB) | Above noise (dB) |
|---|---:|---:|---:|
| Whip | −32 | −26 | 6 |
| Long wire | −20 | −12 | 8 |
| Inverted V | −30 | −13 | 17 |
| Magnetic loop | −40 | −20 | 20 |

### 3.5 Take the radio outdoors

Pack the X6200, portable antenna, fiberglass mast, feed line, headphones and power source. Bring a phone or laptop as needed. Choose an open site where setup is permitted, away from power lines. Repeat the home settings and log noise and audible stations. Compare battery operation, USB connected and external power connected to isolate interference sources.

## 4. SDR and FPGA experiments

Start with demodulated receive audio. For wider-band raw I/Q, verify the available interface, sample rate and data format first.

```mermaid
flowchart LR
    A[X6200] -->|CAT| B[Python dashboard]
    A -->|USB audio| C[PC audio capture]
    C --> D[FFT / FIR / LMS]
    C --> E[FT8 / CW / SSTV]
    D --> B
    E --> B
    B --> F[SQLite / Map]
    C -->|PCM| G[FPGA / AXI-Stream]
```

1. Compare frequency resolution and refresh rate using 1024- and 4096-point FFTs in Python.
2. Try FIR filtering, LMS noise reduction, Goertzel tone detection, CW recognition and digital downconversion.
3. Feed the same PCM samples to an FPGA AXI-Stream pipeline and compare each output with the software reference.

## 5. Dashboard features and development ideas

The dashboard supports CAT control, favorites, CSV playback and comparison, repeated scans, alerts and connection diagnostics. Each waterfall row represents one sequential sweep. Open the [FM sample](../scan_fm_88-108.csv) offline to inspect four historical candidates at 103.9, 96.0, 102.5 and 100.6 MHz.

The following ideas are for future development. Adjust priorities to suit your goals.

| Priority | Features | Goal |
|---|---|---|
| P0 | USB receive audio, live audio FFT and waterfall, automatic recording | Monitor the passband and trigger WAV capture |
| P0 | FT8 integration | Extract call signs, grids and SNR |
| P1 | World map, SQLite log and ADIF export | Track distances, regions and daily activity. Separate reception reports from contacts |
| P1 | Scan and hold, antenna A/B testing, CW decoding | Pause on signals and simplify comparison and identification |
| P2 | SSTV, noise reduction, propagation statistics, LAN listening and FPGA processing | Save images, explore activity by time, listen remotely and accelerate processing |

## 6. Listening log and references

| Date and time (UTC) | Site and antenna | MHz / mode | Call sign or station | Level or SNR with units | Notes |
|---|---|---|---|---|---|
| | | | | | |

- [X6200 user manual](https://radioddity.s3.amazonaws.com/Xiegu_X6200_Manual_20240422.pdf)
- [Digital mode frequencies](https://wiki.moobug.net/amateur_radio/calling_frequencies/)
- [HF bands and propagation times](https://harcmt.org/chasing-squirrels/hf-operating/band-sheet/)
