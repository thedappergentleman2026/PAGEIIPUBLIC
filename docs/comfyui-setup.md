# Connecting ComfyUI to the Social app (8 Dec 2026)

Status: setup steps for you. The app side is not built yet.

## How the connection works
- ComfyUI Desktop runs a small local web server on your laptop. The app talks to it at `http://127.0.0.1:<port>`.
- Nothing goes to the internet; everything stays on the laptop.
- When an element is missing, the app:
  1. unloads Qwen from Ollama (one model at a time)
  2. puts the prompt and size into a copy of your workflow and sends it to ComfyUI
  3. waits for it to finish, then saves the image to Output/Generated for you to review (decided 8 Dec). It only makes new decor elements, never backgrounds or characters
  4. tells ComfyUI to free its memory
- ComfyUI must be open while the app generates. You don't need to touch it.

## Step 1: Check ComfyUI works on its own
1. Open the ComfyUI Desktop app.
2. Load your Anima workflow and press **Run** once.
3. Check it makes an image you're happy with. The app will use this workflow exactly as it is, changing only the prompt, size and seed.

## Step 2: Export the workflow in API format (DONE 8 Dec: user/comfyui/image_anima_base_v1.json)
1. With your Anima workflow open in ComfyUI, go to **File → Export Workflow (API)**. (My earlier message said "Workflow → Export (API)". This is the correct name.)
2. Save it as `anima-workflow.json` in the `user\comfyui\` folder inside the app folder.
   - If ComfyUI saves it straight to your Downloads folder without asking, move it there in File Explorer.
3. You must use the "(API)" export. The normal save is a different format that the app can't send.

## Step 3: Find ComfyUI's port (DONE 8 Dec: 8188, ComfyUI 0.46.4, Intel Iris Xe graphics)
Keep ComfyUI open, then in PowerShell run:
```powershell
Get-NetTCPConnection -State Listen | Where-Object { (Get-Process -Id $_.OwningProcess).ProcessName -match 'python|comfy' } | Select-Object LocalAddress, LocalPort, @{n='Process';e={(Get-Process -Id $_.OwningProcess).ProcessName}}
```
This lists the ports that ComfyUI's processes are listening on. Then test each port it shows (replace 8000 with the number):
```powershell
Invoke-RestMethod http://127.0.0.1:8000/system_stats | ConvertTo-Json -Depth 5
```
If you get text with `comfyui_version` and `devices`, that's the right port. Send me that output: it also tells me what ComfyUI is running on (CPU or graphics), which affects how long images take.

## Step 4: Tell me
- That `anima-workflow.json` is in place
- The port, and the `system_stats` output
- What each brand colour is for

Then I'll read the workflow, find the prompt, size and seed nodes, and build the connection with tests (using a fake ComfyUI, like the fake Ollama).

## Sources
- [Workflow API format (Comfy docs)](https://docs.comfy.org/development/api-development/workflow-api-format)
- [Startup arguments in Comfy Desktop (ports)](https://docs.comfy.org/installation/desktop/usage/build-startup-arguments)

## LivePortrait test (10 Dec): moving faces
Goal: find out if LivePortrait can make your characters blink and move on your laptop, and how long it takes.
1. In ComfyUI open **Manager > Custom Nodes Manager**. Search and install: **ComfyUI-LivePortraitKJ** (by kijai), **ComfyUI-KJNodes**, **ComfyUI-VideoHelperSuite**. Restart ComfyUI when it asks. Keep `--cpu` in the startup arguments.
2. Get the workflow: Comfy's hub page "LivePortrait for facial expression" > **Download workflow**, then drag the file into ComfyUI. If it says nodes are missing, use **Manager > Install Missing Custom Nodes**.
3. Face finder: if the workflow uses InsightFace, switch to the **MediaPipe** option (InsightFace is non-commercial only). If you cannot find it, tell me what the face nodes are called.
4. Inputs: **Load Image** = a character cut-out with a clear face (e.g. one of your main characters). **Load Video** = a 5 to 10 second phone video of your own face, looking at the camera, blinking and moving a little (or the example video).
5. Press **Run**. The first run downloads the models. Note the time.
6. Note down: the time, whether the face was found (if not, nothing moves), how it looks, and any error.

## Animation test: Wan 2.2 5B (10 Dec)
Goal: see how close an AI video gets to your reference (only hair, clothes and particles move) and how long it takes.
1. In ComfyUI, open the **Template Library** and search **Wan2.2 5B**. Open "Wan 2.2 5B Video Generation". When it asks to download the missing models, accept (large downloads). The three files:
   `wan2.2_ti2v_5B_fp16.safetensors` (models/diffusion_models), `umt5_xxl_fp8_e4m3fn_scaled.safetensors` (models/text_encoders), `wan2.2_vae.safetensors` (models/vae). Keep `--cpu` in the startup arguments.
2. Click the **Load image** box and press **Ctrl+B** to switch it on (image to video). Load a character picture made at 352x640.
3. In the **Wan22ImageToVideoLatent** box set: width **352**, height **640**, length **49** (2 seconds; it must be 4 x a number + 1), batch 1.
4. Leave the sampler as it is: steps 20, cfg 5, uni_pc, simple. In **Create Video** leave fps 24.
5. Positive prompt:
   `anime illustration of a young man with messy dark brown hair, red eyes and a smile, wearing an open black jacket over a white shirt, one hand raised near his face, in front of a dark red background. He holds the same pose, his face and hands stay still. His hair sways gently, the edges of his jacket move slightly, his chest rises and falls with slow breathing. Static camera, no camera movement, smooth idle animation`
   Negative prompt:
   `camera movement, zoom, pan, walking, talking, mouth moving, head turning, hand moving, changing pose, morphing, distorted face, extra fingers, extra limbs, particles, blurry, flicker, text, watermark`
6. Press **Run** and note the start time. Note down: the total time, how the movement looks, and any error (out of memory is possible with 16 GB; if so, there are smaller versions of the model to try).

