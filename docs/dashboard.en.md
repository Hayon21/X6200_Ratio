# X6200 Offline Dashboard (PyQt5)

> English version | [中文版](./dashboard.zh.md) · [Listening and operating guide](./x6200-playbook.en.md)

A **fully offline** desktop control dashboard for the Xiegu X6200.
No AI/MCP required — double-click to launch, and handle daily
frequency tuning, S-meter monitoring, and band scanning offline.

## Quick Start

```
1. Power on the radio, connect DEV port to PC (CH342 driver installed)
2. Double-click start_dashboard.bat    # or run: python app/main.py
3. Click [连接电台] (Connect)          # auto-detect serial + auto-start rigctld
4. Use it
```

## Features

| Feature | Description |
|---|---|
| One-click connect | Auto-detect CAT serial, auto-start rigctld, verify link |
| Frequency tuning | Dial + step dropdown (10Hz~100kHz) + direct MHz input + live readback |
| S-meter | Arc gauge, −54…+60 dB (S9 = 0 dB), S0~S9 scale, peak hold |
| Power / SWR | The setting is a percentage. During confirmed TX the dashboard requests watts and SWR. Unavailable values appear as --. |
| Band scan | Start/stop MHz + step kHz + dwell time, live chart + peak annotation + threshold line |
| Band shortcuts | 160m/80m/40m/20m/15m/10m/6m/FM-broadcast, jump to default freq + mode |
| Mode switch | USB/LSB/CW/AM/FM/WFM |
| FT8 presets | WSJT-X standard band centers (1.8~50.3 MHz, 10 slots) one-click jump |
| ATU | Logs the command response. Check tuning status on the radio. |
| Front-end switches | ATT / Preamp / NR toggle buttons |
| Memory channels | Save freq+mode to local JSON, recall/delete from list, double-click recall |
| Scan CSV export | Export scan result (freq, level) to file |
| Log panel | Timestamped records of connect/tune/scan |

## Tech Stack

- **Python 3.8** (PyQt5 5.15.11 + matplotlib 3.7.5 pre-installed, zero extra installs)
- **Communication**: socket direct to rigctld network protocol (TCP 4532),
  persistent connection, no process overhead
- One worker serializes CAT commands and polls every 500 ms when idle. Scans have exclusive access to this connection.
- **Spectrum plot**: matplotlib `FigureCanvasQTAgg` embedded

## File Layout

```
X6200_Ratio/
  app/
    main.py            # entry point (runs from any cwd)
    main_window.py     # main window: assembles widgets + connect/scan lifecycle
    config.py          # constants: bands/modes/steps/port/FT8
    rigctl.py          # RigctlClient: socket comm layer
    rigctl_manager.py  # RigctldManager: serial detect/start/stop
    channel_store.py   # memory channel JSON persistence
    workers.py         # RadioWorker · CAT
    scan_analysis.py   # shared scan and peak detection
    scan_cli.py        # CLI and reports
    widgets/
      freq_control.py  # frequency tuning widget
      meter.py         # S-meter (QPainter drawn)
      scan_review.py   # candidates and comparison
      waterfall.py     # sweep history
      scan_plot.py     # scan chart (matplotlib embedded)
  start_dashboard.bat  # double-click launcher
```

## Connection Chain

```
GUI (PyQt5)
  └─ RigctlClient ── TCP:4532 ──► rigctld ── serial 19200 ──► X6200 (DEV port)
```

- The dashboard reuses an existing service or probes serial ports and starts rigctld. On exit it stops only its own service.
- PTT is disabled by default. Release the CAT port in wfview before connecting.

## Scanning and listening

The broadcast preset tunes to 100 MHz and selects 88–108 MHz in 100 kHz steps. The 20m preset tunes to 14.200 MHz and selects 14.000–14.350 MHz in 5 kHz steps. Edit the range directly to keep the current listening frequency before scanning. Broadcast scans verify WFM readback. On completion, cancellation or error the worker attempts to restore the original frequency, mode and bandwidth. Double-click the plot to listen.

Each point uses the median of up to ten samples on each side plus the current sample. With fewer than three valid readings the full scan median applies. Adjacent points at least 5 dB above this baseline form one candidate. Listen at the strongest point to confirm reception.

## Candidates and history playback

Open `scan_fm_88-108.csv` with 打开历史 to review four candidates offline. 逐点回放 displays samples in frequency order, batching long records. Playback itself sends no radio commands. The importer accepts headerless CLI files in kHz and dashboard files with an MHz header.

导入对比 overlays a reference trace. The table shows current strength minus the reference at the same frequency. A dash indicates unavailable data. 清除对比 removes the reference. Select a candidate and mode, then choose 收藏 to save it in `channels.json`. Double-click a row to listen with a connected radio.

## Repeated scans and alerts

Enable 循环扫频 and start scanning. After restoring the original tuning, the worker waits 3 seconds by default, adjustable from 1 to 3600 seconds. 停止 cancels sampling or the wait. 瀑布图 shows the last 60 passes on the same grid with the newest at the top. Changing the grid clears older rows. Each row represents one sequential sweep, so time resolution depends on sweep duration. Loading a historical file also adds a row.

Both alerts start disabled with a shared default threshold of −18 dB relative to S9. 定频告警 triggers at the threshold and rearms 2 dB below it. 候选台告警 reports newly qualifying peaks after a full sweep and suppresses repeated alerts at the same frequency. Alerts use the system beep, window notification and log.

## Connection diagnostics and recovery

连接诊断 records executable paths, port, handshake time and retry causes. Retry manually if the initial connection fails. A later disconnect stops repeated scans and discards pending commands. Automatic retries start after 1 second and back off to 15 seconds. 取消重连 cancels retries. Polling resumes on reconnection. Check the radio frequency and mode before restarting a scan.

## Antenna and interference tests

Open 天线与干扰测试. The antenna defaults to a 10 cm fiberglass antenna. Enter the actual power source, relative angle and notes. Choose a consistent 0° direction.

### Compare USB conditions first

1. Keep the location, battery supply, filter width, gain, preamp and attenuation fixed. Connect the radio and select 40m 五点快测 to sample 7.100, 7.105, 7.110, 7.115 and 7.120 MHz in LSB. The app then attempts to restore the original frequency, mode and bandwidth.
2. Disconnect in the dashboard and unplug USB. Select 填入 40m 对照频点, set LSB on the radio and tune each frequency. Append one reading per line, for example `7.100 S4` or `7.105 -29`. The form also accepts `S9+5`. S9 is 0 dB and each step below S9 is estimated at 6 dB. Check the time and USB checkbox before saving. For consistent readings, use the front panel for both conditions.
3. In 历史与 A/B 对比 select the connected record and press 设为 A. Select the disconnected record as B. A negative B minus A noise difference means a lower reading after unplugging. Repeat and compare speech clarity. Change only power, antenna or angle for other comparisons.

### Scheduled tests and analysis

Select bands and start a single round or 24-hour monitoring. The default is 40 m and 20 m every 15 minutes. Missed intervals are skipped. Custom scans use dashboard settings. Keep the PC awake and the app running. Closing the test window, stopping or losing the connection ends the schedule. Completed bands are saved to `noise-monitor.sqlite3` in the project root. History supports replay, raw CSV export and summary CSV export.

The median of multiple points estimates the noise floor. Single points represent received levels only. Four or more evenly spaced peaks may indicate interference or regular channel spacing. Trends cover 24 hours ending at the last matching measurement. The angle view compares historical medians. Hourly rankings use peak contrast, candidate count and noise floor under matching conditions. Check sample sizes and listen to verify results. Set the actual timestamp and conditions before importing old CSV files.

## Command line and debugging

With rigctld running, use these commands from the project root. HF endpoints use kHz, broadcast endpoints use MHz and steps use kHz. CLI CSV files use kHz and dashboard exports use MHz. Repeated scans add a timestamp.

```
python -m app.scan_cli band 14000 14350 5
python -m app.scan_cli fm 88 108 100
```

Set SIMULATE = True in app/config.py to preview the meter offline.
