# Third-Party Licenses

This project uses the following open-source libraries and tools. We are grateful to all the developers and maintainers of these projects.

## Python Dependencies

### Coqui TTS
- **License**: Mozilla Public License 2.0 (MPL 2.0)
- **URL**: https://github.com/coqui-ai/TTS
- **Description**: A text-to-speech toolkit built on PyTorch

### Certifi
- **License**: Mozilla Public License 2.0 (MPL 2.0)
- **URL**: https://github.com/certifi/python-certifi
- **Description**: Python package for providing Mozilla's CA Bundle

### Transformers
- **License**: Apache License 2.0
- **URL**: https://github.com/huggingface/transformers
- **Description**: State-of-the-art natural language processing library by Hugging Face

### PyTorch (torch, torchvision, torchaudio)
- **License**: BSD License
- **URL**: https://pytorch.org
- **Description**: Open-source machine learning framework

### OpenAI Whisper
- **License**: MIT License
- **URL**: https://github.com/openai/whisper
- **Description**: Robust speech recognition model by OpenAI

### Vosk
- **License**: Apache License 2.0
- **URL**: https://github.com/alphacep/vosk-api
- **Description**: Offline speech recognition toolkit

### Pygame
- **License**: GNU Lesser General Public License v2.1 or later (LGPL-2.1+)
- **URL**: https://www.pygame.org
- **Description**: Python library for creating games and multimedia applications

### SpeechRecognition
- **License**: BSD License
- **URL**: https://github.com/Uberi/speech_recognition
- **Description**: Python library for performing speech recognition

### PyAudio
- **License**: MIT License
- **URL**: https://people.csail.mit.edu/hubert/pyaudio/
- **Description**: Python bindings for PortAudio for audio I/O

### NumPy
- **License**: BSD License
- **URL**: https://numpy.org
- **Description**: Fundamental package for numerical computing in Python

### Librosa
- **License**: ISC License
- **URL**: https://librosa.org
- **Description**: Python library for audio and music analysis

### kokoro-onnx
- **License**: MIT License
- **URL**: https://github.com/thewh1teagle/kokoro-onnx
- **Description**: ONNX Runtime wrapper for the Kokoro text-to-speech model

### Kokoro-82M (model weights)
- **License**: Apache License 2.0
- **URL**: https://huggingface.co/hexgrad/Kokoro-82M
- **Description**: 82M-parameter text-to-speech model, downloaded on demand (int8 ONNX build, ~120 MB)

### ONNX Runtime
- **License**: MIT License
- **URL**: https://github.com/microsoft/onnxruntime
- **Description**: Cross-platform inference engine used to run Kokoro on the CPU

### espeakng-loader / eSpeak NG
- **License**: eSpeak NG is GPL-3.0-or-later (the loader package is a separate project - confirm its license before release)
- **URL**: https://github.com/thewh1teagle/espeakng-loader
- **Description**: Supplies the eSpeak NG library kokoro-onnx uses to turn text into phonemes

## Model weights downloaded by the app

### Qwen3-TTS 12Hz 1.7B CustomVoice (model weights) and qwen-tts
- **License**: Apache License 2.0
- **URL**: https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice and https://github.com/QwenLM/Qwen3-TTS
- **Description**: Optional text-to-speech engine. The package is installed by you, the model (~4.5 GB) is downloaded on demand

### XTTS-v2 (model weights)
- **License**: Coqui Public Model License (CPML), **not** an open-source license; non-commercial use unless you hold a commercial license from Coqui
- **URL**: https://coqui.ai/cpml
- **Description**: Multilingual speech model with voice cloning. Downloaded only after you accept the license in the app. Not bundled with Audiovane.

Other models the app can download (the VCTK VITS voice via Coqui TTS, Whisper models, Vosk models) are under their own licenses; check each model's source before redistributing or using it commercially.

## System Dependencies

### FFmpeg
- **License**: LGPL 2.1+ or GPL 2+
- **URL**: https://ffmpeg.org
- **Description**: Complete, cross-platform solution to record, convert, and stream audio and video (required for video/audio subtitle extraction)

## License Compliance

Each dependency is used in accordance with its respective license terms. The respective license files can be found in the source repositories of each project.

For more information about any of these licenses, please visit:
- Mozilla Public License 2.0: https://www.mozilla.org/en-US/MPL/2.0/
- Apache License 2.0: https://www.apache.org/licenses/LICENSE-2.0
- MIT License: https://opensource.org/licenses/MIT
- BSD License: https://opensource.org/licenses/BSD-3-Clause
- GNU LGPL: https://www.gnu.org/licenses/lgpl-3.0.en.html
- ISC License: https://opensource.org/licenses/ISC

---

*This file was generated to document all third-party libraries and dependencies used in the Audiovane project.*
