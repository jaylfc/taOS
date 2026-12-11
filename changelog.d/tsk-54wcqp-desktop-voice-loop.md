### Added
- Desktop chat voice loop (#127): the composer now has a mic button that captures mic audio at 16 kHz, closes the utterance when speech pauses, sends it to `/api/device/v1/voice` for local transcription, posts the transcript as a chat message, and plays the agent's finished reply from the streamed PCM of `/api/device/v1/voice/tts`. There is no wake word and no interrupt-on-speech.
