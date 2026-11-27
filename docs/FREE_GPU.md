# Pictures and film for free

The studio's words come from a language model (Groq's free tier is the default). The pictures and motion come from
two open models, **FLUX.2 [klein] 4B** (pictures, Apache 2.0) and **Wan 2.2 TI2V-5B** (motion, Apache 2.0), which need
a GPU. `gpu/server.py` runs them; the app talks to it when `.env` says:

```
GPU_BACKEND=local
GPU_URL=<where the server is>
GPU_TOKEN=<the same long random string on both sides>
```

Until then `GPU_BACKEND=fake` draws placeholders, so you can try everything else.

There are three free places to run the server. None of them has been timed for this guide, so run
`make smoke` (see the main README) on the first one you try, and check its numbers before relying on it.

## 1. On this Mac (Apple Silicon): free, private, slow

Good for **pictures**. The motion model is far too slow and large for a 16 GB Mac, so keep every postcard on
"illustration" or "AI-painted photograph" and let the film use its gentle pan instead of "Animated illustration".

```bash
python3 -m venv .venv-gpu
.venv-gpu/bin/pip install torch -r gpu/requirements.txt
```

Put a long random string in `.env` as `GPU_TOKEN`, set `GPU_BACKEND=local` and `GPU_URL=http://127.0.0.1:8080`, then
in a second terminal:

```bash
GPU_TOKEN=<the same string> make gpu-mac
```

The first picture downloads the model weights (several GB) into `~/.cache/huggingface`. FLUX.2 [klein] 4B plus its
text encoder is a tight fit in 16 GB of shared memory: close other heavy apps. If it runs out of memory, try
`DTYPE=float16`. Expect each picture to take a minute or more.

## 2. Kaggle notebook: free NVIDIA GPU, about 30 hours a week

Kaggle gives verified accounts free GPU time (T4 or P100, 16 GB). That's enough for pictures and, slowly, motion.
Your blurred photos and the picture prompts go to Kaggle's machine (Google), and are gone when the session ends.

1. Create a notebook, set **Accelerator: GPU** and turn **Internet on** (needs a verified phone number).
2. Add `gpu/server.py` to the notebook (upload it, or paste it into a cell that starts with `%%writefile server.py`).
3. Run:

```python
!pip install -q "diffusers>=0.43" "transformers>=4.57" accelerate sentencepiece imageio imageio-ffmpeg fastapi "uvicorn[standard]" python-multipart
!wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O cloudflared && chmod +x cloudflared

import os, subprocess
os.environ.update(GPU_TOKEN="<your long random string>", DTYPE="float16", CPU_OFFLOAD="1", MODEL_SWAP="1")
server = subprocess.Popen(["uvicorn", "server:app", "--host", "127.0.0.1", "--port", "8080", "--workers", "1"])
```

```python
!./cloudflared tunnel --url http://127.0.0.1:8080
```

4. The tunnel prints an address ending in `trycloudflare.com`. Put it in `.env` as `GPU_URL` (with the same
   `GPU_TOKEN`), restart `make personal`, and make your pictures. The address changes every session.

T4 and P100 cards don't do `bfloat16` well, hence `DTYPE=float16`. If pictures come out black or noisy, try
`DTYPE=float32` (slower, more memory, still with `CPU_OFFLOAD=1`).

## 3. Google Colab: free T4, shorter sessions

The same steps as Kaggle work in a Colab notebook with a T4 runtime. Free sessions are shorter and can be stopped
when idle, so make the pictures for one story in one sitting.

## Hugging Face Spaces

`hf_space/` runs the same models on a ZeroGPU Space. Hosting your own ZeroGPU Space needs a paid Hugging Face
PRO account, so it isn't the free route. It's the easiest one if you have PRO.

## What each choice costs in time

| Where | Pictures | Motion ("Animated illustration") | Privacy |
| --- | --- | --- | --- |
| This Mac | Yes, slow | Not practical | Nothing leaves your computer |
| Kaggle / Colab | Yes | Yes, a few minutes per clip | Runs on Google's machine for the session |
| Your own NVIDIA PC (24 GB) | Fast | Yes | Nothing leaves your network |

The "Moving oil paintings" film look repaints every scene once more before the film is assembled, so it needs a GPU
for one extra picture per postcard.
