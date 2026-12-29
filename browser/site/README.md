---
title: MirrXor
emoji: 🪞
colorFrom: green
colorTo: gray
sdk: static
app_file: index.html
---

# MirrXor · Pulse study

Experimental camera or local video pulse estimation for one consenting adult.
Choose Start camera or Open video, confirm consent and hold still in even
light for 20 seconds. If embedding blocks camera access, open the app in
its own HTTPS tab. Stop releases capture and clears the session.

This static build uses POS in the browser. No RhythmFormer checkpoint,
user media or inference service is included. A live trace is provisional.
Signal quality measures spectral concentration. Lighting, movement, camera
processing, compression, skin tone and face detection errors can all affect
the result. A strong periodic signal can still be wrong. Do not use for
diagnosis, monitoring, surveillance, identification or health decisions.

The app does not send video or results, request microphone access, record
media or run analytics. The host may log static page and asset requests.

Includes OpenCV.js under Apache 2.0, the frontal-face cascade with the
Intel license embedded in face.xml, and ONNX Runtime Web under MIT.
See OpenCV-LICENSE.txt and ORT-LICENSE.txt.
