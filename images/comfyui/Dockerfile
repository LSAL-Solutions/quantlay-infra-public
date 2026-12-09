# ComfyUI for video generation on DGX Spark (GB10, SM121): LTX-2.5 (Lightricks, 22B, video with audio) through
# ComfyUI's own LTX nodes and the LTX-2.5 workflows it ships (Templates → Video: text, image, first and last frame to
# video). platform/llm/35-video-ltx.yaml runs it on spark1. The weights are not in the image: they come read-only from
# the node's Hugging Face cache, the way the vLLM arms get theirs (platform/llm/video-ltx/extra_model_paths.yaml).
#
# PyTorch is the official CUDA 13.0 build for arm64 (its wheels carry CUDA, cuDNN and NCCL; the driver comes from the
# node through RuntimeClass nvidia). ComfyUI's requirements go in with torch and torchvision held to those builds, so
# nothing swaps them for another torch. gcc, libc6-dev and python3.12-dev are for Triton (the LTX-2.5 int8 kernels): it
# compiles its CUDA driver helper with the system C compiler against Python.h the first time it runs, and without them
# the first render stops at the text encoder ("Failed to find C compiler"); its kernels land in TRITON_CACHE_DIR. No ComfyUI-Manager and no custom nodes: LTX-2.5 is in ComfyUI itself, and the
# llm namespace has no internet egress.
#
# CI builds it (.github/workflows/images.yml) on any pull request that changes it, pushing
# registry.local:5000/comfyui:<commit>; pin the digest from the job summary in platform/llm/35-video-ltx.yaml.
FROM docker.io/library/ubuntu@sha256:fe81560990fae86dc4743202b2cb4d3df98d0bcf949173cecef15ce1127ef852
ARG COMFYUI=v0.43.0
ARG COMFYUI_COMMIT=426f5eea52a7ece1dd599fff4cb6cd1f352ddd24
ARG TORCH=2.14.1
ARG TORCHVISION=0.29.1
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3.12 python3.12-venv python3.12-dev gcc libc6-dev ca-certificates git tini \
 && rm -rf /var/lib/apt/lists/* \
 && python3.12 -m venv /opt/venv
RUN pip install --index-url https://download.pytorch.org/whl/cu130 "torch==${TORCH}+cu130" "torchvision==${TORCHVISION}+cu130"
RUN git clone --depth 1 --branch "${COMFYUI}" https://github.com/comfyanonymous/ComfyUI /opt/comfyui \
 && test "$(git -C /opt/comfyui rev-parse HEAD)" = "${COMFYUI_COMMIT}" \
 && rm -rf /opt/comfyui/.git \
 && printf 'torch==%s+cu130\ntorchvision==%s+cu130\n' "${TORCH}" "${TORCHVISION}" > /opt/torch-pins.txt \
 && pip install -r /opt/comfyui/requirements.txt -c /opt/torch-pins.txt \
 && python -c "import torch, torchvision, comfy_kitchen, av; assert torch.version.cuda.startswith('13.'), torch.version.cuda; print('torch', torch.__version__, 'cuda', torch.version.cuda, 'torchvision', torchvision.__version__)" \
 && printf '#include <Python.h>\nint main(void){return 0;}\n' | gcc -x c - -fsyntax-only -I"$(python -c 'import sysconfig; print(sysconfig.get_paths()["include"])')" \
 && python -c "import triton; from triton.runtime.build import _find_compiler; print('triton', triton.__version__, 'cc', _find_compiler('c'))"
WORKDIR /opt/comfyui
USER 1000:1000
ENTRYPOINT ["/usr/bin/tini", "--", "python", "/opt/comfyui/main.py"]
