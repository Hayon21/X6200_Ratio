# X6200 reception checks

## 1. Automated measurements

Connect the dashboard. The trend and blocklist tab retains the latest 300 samples at one frequency. Tuning clears the trace. Exact Hz matches suppress candidates, alerts and automatic holds while preserving measurements. Enable the five-second hold to listen once per continuous above-threshold region. A new threshold or blocklist takes effect on the next sweep. Keep PTT released during scans.

Close the dashboard and run `python -m app.receive_watch --seconds 3600 --interval 2` to log an hour at two-second intervals. CPU and memory refer to the collector. Run `python -m app.reception_report` to group project-root `scan-mode-YYYYMMDD-HHMMSS.csv` files by day. Each headerless row contains kHz and dB relative to S9. Reports retain all peaks.

## 2. Field comparisons

The baseline uses a 10 cm fiberglass antenna on the 10th floor of an urban high-rise, internal battery and USB connected to a computer. Change one factor at a time using an A/B/A sequence. Record time, frequency, mode, bandwidth, preamp, attenuation, AGC, median strength and listening notes. Sample a recognizable station and a nearby quiet frequency for 30 seconds each.

1. Measure with USB connected, close the dashboard, unplug USB and log panel readings, then reconnect. Use manual entries and A/B comparison in the dashboard.
2. Compare antenna orientations, locations, internal battery and a compatible external supply separately. Power down before changing antennas. Stay in receive mode.
3. Toggle NR, NB and AGC individually on the same speech signal. Record intelligible words, distortion and impulse noise, then restore settings. Compare panel tuning with the dashboard and separately test actual USB reconnection.

## 3. Interpretation

When readings stay at −54 dB, compare the panel meter with received audio. Allow readings to settle after a mode change. A preamp may raise both signal and noise. Different modes and bandwidths cannot directly establish antenna gain. See [audio notes](audio-probe.en.md) for offline FT8 decoding.

## 4. Reception log for 18–19 December 2026

[18 December sweeps](../reports/reception-2026-12-18.en.md) · [19 December follow-up](../reports/reception-2026-12-19.en.md) · [Listening guide](x6200-playbook.en.md)

**Start by comparing antennas on the same frequency.** The 10 cm fiberglass antenna may limit HF reception. Quarter wavelengths at 7, 14, 28 and 100 MHz are about 10.7, 5.36, 2.68 and 0.75 m respectively. Length alone cannot establish efficiency. The antenna model, matching network and intended bands remain unknown.

- The FM sweep identified 95.9, 103.8 and 100.6 MHz. Also try 103.9 MHz. Station identities remain unconfirmed.
- The first sweep showed a peak at 28.300 MHz. The next day’s extended sweep peaked at 28.310 MHz without meeting the local detection threshold. Persistence is unconfirmed.
- All 282 AM readings across 0.531–1.602, 5.9–6.2 and 9.4–9.9 MHz were −54 dB. On retesting 999 kHz and 6 MHz, USB mode gave about −26 to −27 dB. Compare panel readings, audio and CAT values.
- At 14.155 MHz the 10 dB preamp raised readings from −25 to −26 dB to between −19 and −22 dB. An improvement in signal-to-noise ratio remains unverified.

## 5. Antenna options and budget

These are planning estimates in CNY. Current prices have not been checked. No alternative antenna has been purchased or tested as part of this work. Borrow or trial one first.

| Option | Budget (CNY) | Use and limits |
|---|---:|---|
| 5–10 m insulated wire and terminals | 20–40 | Try indoor HF reception along a window. Monitor any rise in noise |
| MLA-30+ active receive loop | 100–200 | About 0.5–30 MHz. Rotate for minimum interference and use the supplied injector. Excludes FM broadcast |
| BNC adapter and jumper, ferrites | 20–40, 20–50 | Verify the 50 Ω BNC connection and injector orientation. Test common-mode interference as needed |
| 2.5–5.6 m whip | 80–300 | Use an independent outdoor support. Allow 150–350 for a 5.6 m whip with a stand |
| EFHW end-fed half-wave | TBD | Outdoor option. Start with roughly 10, 20 or 40 m of wire for the 20, 40 or 80 m bands |
| NanoVNA | 200–500 | Later work on matching, impedance, S11 and common-mode chokes |

Allow roughly 160–330 CNY initially for the loop, adapter, wire and ferrites. Defer an amplifier, external tuner and extra preamp. **Use the loop and test wire for reception only. Disable transmission, ATU tuning and SWR scans.** Keep wires inside the apartment and away from power lines. Follow the [radio manual](https://radioddity.s3.amazonaws.com/Xiegu_X6200_Manual_20240925.pdf) for grounding and the [loop instructions](https://www.tecsunradios.com.au/store/wp-content/uploads/2021/10/MLA-30-User-Instructions-v3.pdf) for connections.

## 6. Seven-day starter plan (pending)

Start with comfortable volume, minimum squelch, high RF gain and AGC AUTO. Start with PRE, ATT, NR, NB and ATU off. Use default WFM bandwidth, about 6 kHz for AM, 2.4 kHz for SSB voice, 3 kHz USB for FT8 and 500 Hz for CW.

1. Listen to the FM candidates and practice mode, step, squelch and gain adjustments.
2. Compare the original antenna with an indoor receive wire using the A/B/A procedure in section 2.
3. Vary USB connection, window placement, lighting, chargers and monitor one at a time. Log interference.
4. Try 7.050–7.200 MHz LSB at night and 14.100–14.350 MHz USB by day. For AM broadcasts try 5.9–6.2 MHz at night or 11.6–12.1 MHz by day.
5. Synchronize time and verify audio input. Try 7.074 or 14.074 MHz USB with WSJT-X in receive-only mode. Record FT8 call signs, grids and SNR.
6. Cycle through bands and summarize hourly noise, candidate peaks and decodes.
7. Compare intelligibility, decode counts and signal above the noise floor under matched conditions. Choose an antenna and location.

## 7. Future projects and open questions

Explore FT8 reception maps and distances, 24-hour propagation heat maps, a home interference log, matching experiments, and FFT, DDC, CIC/FIR, demodulation and live waterfall work with a separate SDR and FPGA. Raw IQ access on the X6200 remains unconfirmed. Record the city, balcony enclosure, metal window grilles, antenna model or photo and preferred activity when available.
