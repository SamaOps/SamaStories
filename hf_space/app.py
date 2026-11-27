"""Private Hugging Face ZeroGPU Space with the same three operations as gpu/server.py.

Create a Gradio Space, choose ZeroGPU hardware, set it to Private, and push these files.
The backend calls it with gradio_client and Sama's token (GPU_BACKEND=hf_space).
"""
import tempfile
import gradio as gr
import spaces
import torch
from diffusers import AutoencoderKLWan, Flux2KleinPipeline, WanImageToVideoPipeline
from diffusers.utils import export_to_video
from PIL import Image

# ZeroGPU pattern: load at module level and move to cuda; the GPU attaches only inside @spaces.GPU calls.
image_pipe = Flux2KleinPipeline.from_pretrained("black-forest-labs/FLUX.2-klein-4B", torch_dtype=torch.bfloat16).to("cuda")
vae = AutoencoderKLWan.from_pretrained("Wan-AI/Wan2.2-TI2V-5B-Diffusers", subfolder="vae", torch_dtype=torch.float32)
video_pipe = WanImageToVideoPipeline.from_pretrained("Wan-AI/Wan2.2-TI2V-5B-Diffusers", vae=vae, torch_dtype=torch.bfloat16).to("cuda")


def _open(path):
    return Image.open(path).convert("RGB") if path else None


@spaces.GPU(duration=60)
def generate(prompt: str, ref: str | None, seed: int, width: int, height: int):
    refs = [x for x in [_open(ref)] if x]
    g = torch.Generator("cuda").manual_seed(int(seed))
    return image_pipe(image=refs or None, prompt=prompt, width=int(width) // 16 * 16, height=int(height) // 16 * 16,
                      num_inference_steps=4, generator=g).images[0]


@spaces.GPU(duration=60)
def edit(prompt: str, photo: str, ref: str | None, seed: int, width: int, height: int):
    inputs = [x for x in [_open(photo), _open(ref)] if x]
    g = torch.Generator("cuda").manual_seed(int(seed))
    return image_pipe(image=inputs, prompt=prompt, width=int(width) // 16 * 16, height=int(height) // 16 * 16,
                      num_inference_steps=4, generator=g).images[0]


@spaces.GPU(duration=300)
def animate(image: str, prompt: str, negative: str, seed: int, num_frames: int):
    still = _open(image)
    w, h = still.width // 32 * 32, still.height // 32 * 32
    g = torch.Generator("cuda").manual_seed(int(seed))
    frames = video_pipe(image=still.resize((w, h)), prompt=prompt, negative_prompt=negative, height=h, width=w,
                        num_frames=int(num_frames), num_inference_steps=40, guidance_scale=5.0, generator=g).frames[0]
    out = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False).name
    export_to_video(frames, out, fps=24)
    return out


num = lambda label, v: gr.Number(label=label, value=v, precision=0)
demo = gr.TabbedInterface([
    gr.Interface(generate, [gr.Textbox(label="prompt"), gr.Image(type="filepath", label="style reference"), num("seed", 0), num("width", 1152), num("height", 960)],
                 gr.Image(type="filepath"), api_name="generate"),
    gr.Interface(edit, [gr.Textbox(label="prompt"), gr.Image(type="filepath", label="photo"), gr.Image(type="filepath", label="style reference"),
                        num("seed", 0), num("width", 1152), num("height", 960)], gr.Image(type="filepath"), api_name="edit"),
    gr.Interface(animate, [gr.Image(type="filepath", label="still"), gr.Textbox(label="motion"), gr.Textbox(label="negative"), num("seed", 0), num("frames", 121)],
                 gr.Video(), api_name="animate"),
], ["generate", "edit", "animate"])

demo.queue(max_size=20).launch()
