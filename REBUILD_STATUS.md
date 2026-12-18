# PostureAI Rebuild

Target branch: `rebuild/postureai-v2`  
Production branch: `main` (preserved)

## Preservation requirements

- Student registration and login
- Student/admin roles and admin management
- Student profiles and password changes
- Workout history, statistics, and account isolation
- All 15 supported exercises
- Live browser camera capture and MediaPipe pose analysis
- Exercise repetition counting, form scoring, and feedback
- Chatbot and chat history
- Existing PostgreSQL records and deployment compatibility

## Rebuild sequence

1. Establish automated regression tests for the existing exercise and pose foundation.
2. Refactor configuration, database access, and application startup without changing the existing schema or deleting data.
3. Separate camera frame ingestion, pose inference, exercise analysis, and response serialization.
4. Improve student/admin interfaces while retaining all existing routes and workflows.
5. Add integration tests for authentication, account isolation, workouts, and camera APIs.
6. Validate the deployment command, dependencies, and production environment before proposing a merge.

## Completed in the rebuild branch

- Added regression coverage for the 15-exercise registry, pose detector blank-frame behavior, account validation, workout ownership scoping, and all ten advanced analyzers' missing-landmark response contract.
- Corrected CI setup order so Xvfb is installed before tests that require a virtual display.
- Reduced browser camera uploads to a 640px maximum width and JPEG quality 0.72, matching the server's existing 640px inference input and reducing unnecessary upload/resize work.
- Reduced the camera request timeout to 18 seconds while retaining automatic retry/backoff and the local webcam preview.
- Removed an obsolete no-op assignment in the front-raise analyzer.

## MediaPipe compatibility

The current implementation uses the legacy `mp.solutions` API. Keep `mediapipe==0.10.21` pinned until a complete migration to the MediaPipe Tasks API has been implemented and tested. Do not upgrade the package independently of the detector implementation.

## Safety

No production data, secrets, or existing `main` branch files should be deleted or overwritten during this rebuild. A merge into `main` requires a passing test suite and explicit review.
