# Third-Party Notices

PostureAI is distributed under GNU General Public License version 3.0 (GPL-3.0).
The following third-party components are loaded by the browser camera engine.

## MediaPipe Tasks Vision

- Component: `@mediapipe/tasks-vision`
- Version used by the browser worker: `0.10.14`
- Upstream project: https://github.com/google-ai-edge/mediapipe
- License: Apache License 2.0
- License text: https://www.apache.org/licenses/LICENSE-2.0

Apache-2.0 is compatible with GPL-3.0 when the applicable notices and license terms are preserved. The upstream package's copyright and license notices remain applicable.

## Pose Landmarker Lite model

- Model: Pose Landmarker Lite, float16
- Upstream model asset: https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task
- The browser downloads this model from its upstream hosting location at runtime; PostureAI does not modify or rehost the model binary.

Before bundling or redistributing the model binary in an offline installer or Android package, verify the current model-specific license and include its required notices. Do not assume that the model asset's terms are identical to the JavaScript package's terms.

## Runtime delivery

The JavaScript package, WebAssembly runtime, and model are fetched from their upstream CDNs/hosting locations by the browser worker. Network access is required for the first model initialization unless these assets are separately packaged for offline use.
