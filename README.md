# SignCare AI — Healthcare Without Communication Barriers

**Team Wildfire | YCCE HackKumbh 2026**

## Overview

SignCare AI is an AI-powered mobile application designed to bridge the communication gap between healthcare professionals and patients who are deaf or speech-impaired.

The application enables two-way communication using Indian Sign Language (ISL), speech recognition, text translation, and visual sign language representation through a smartphone.

Our solution is entirely software-based and requires no additional external hardware.

## Problem Statement

Deaf and speech-impaired individuals often face significant communication challenges during medical consultations. Healthcare professionals may not understand Indian Sign Language, making it difficult for patients to communicate symptoms, medical concerns, and healthcare needs independently.

Miscommunication during medical consultations can lead to misunderstandings, delayed treatment, and inaccurate clinical interpretations.

## Proposed Solution

SignCare AI transforms a smartphone into an intelligent communication bridge between patients and doctors during in-person medical consultations.

### 1. Sign Language to Text

- The patient opens the application and activates the mobile camera.
- The patient communicates using Indian Sign Language.
- The AI model analyzes hand gestures, facial expressions, and body movements.
- Recognized signs are converted into meaningful text.
- The doctor reads the translated message.
- Optional text-to-speech provides an audio representation of the patient's message.

### 2. Speech to Sign Language

- The doctor speaks using the smartphone microphone.
- Speech recognition converts the doctor's voice into text.
- The text is processed and mapped to supported Indian Sign Language sequences.
- The application displays visual sign language playback and captions for the patient.

### 3. Text to Sign Language

- The doctor enters a message using the mobile keyboard.
- The application processes the entered text.
- Supported sign language sequences are displayed visually to the patient.

## Key Features

- Real-time Indian Sign Language recognition.
- Continuous gesture recognition.
- Sign language to text conversion.
- Speech to text conversion.
- Speech to sign language representation.
- Text to sign language representation.
- Clinical sentence reconstruction.
- AI confidence monitoring.
- Patient confirmation for uncertain medical translations.
- Accessible and user-friendly mobile interface.
- High-contrast captions and adjustable text size.
- No additional hardware required.

## Application User Flow

1. Open the SignCare AI mobile application.
2. Select the preferred communication mode.
3. Grant camera or microphone permissions as required.
4. Perform signs, speak, or enter text.
5. Process the input using AI.
6. Display the translated output.
7. Confirm or correct uncertain interpretations.
8. Continue the conversation.

## Proposed Technology Stack

| Component | Technology |
|---|---|
| Mobile Application | To be finalized |
| AI and Machine Learning | Python |
| Gesture Recognition | MediaPipe |
| Temporal Sign Recognition | LSTM / GRU |
| Backend | FastAPI |
| Speech Recognition | Speech-to-Text API |
| Sign Language Representation | ISL visual playback |
| Version Control | Git and GitHub |

## Clinical Safety

The application aims to reduce communication errors through confidence-based recognition, patient confirmation, and clarification requests.

Unrecognized or uncertain medical signs must not be silently converted into definitive clinical statements.

SignCare AI is a communication assistance tool, not a medical diagnosis system or a replacement for qualified interpreters.

## Expected Impact

- Improved accessibility in healthcare.
- Greater independence for deaf and speech-impaired patients.
- Reduced communication barriers between doctors and patients.
- Improved understanding of symptoms and medical instructions.
- Affordable smartphone-based communication assistance.
- More inclusive healthcare experiences.

## Future Scope

- Regional language support.
- Expanded Indian Sign Language vocabulary.
- Offline recognition.
- Improved clinical vocabulary recognition.
- Secure consultation summaries.
- Integration with healthcare platforms.

## Project Status

Under active development during YCCE HackKumbh 2026.

## Team

**Team Wildfire**

Built with the vision of making healthcare accessible to everyone.

---

**SignCare AI — Every Sign Matters. Every Voice Deserves to Be Heard.**