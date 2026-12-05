# AI Voice Enhancement Studio

Offline Windows desktop application for microphone recording, audio import, CPU-based noise reduction, voice shaping, preview and export.

## Current MVP
- Microphone device selection and recording
- Input level meter
- Import WAV, MP3, M4A and FLAC
- Offline spectral noise reduction
- Conservative voice profile shaping
- Original/enhanced playback
- Export WAV, MP3 and FLAC

## Important
This first build uses local spectral noise reduction and professional DSP, not a cloud AI service. It preserves the original voice and runs on CPU. Advanced neural restoration can be added in a later release after model packaging and CPU performance validation.

## Build
GitHub Actions workflow: **Build AI Voice Enhancement Studio (Windows Portable)**.
