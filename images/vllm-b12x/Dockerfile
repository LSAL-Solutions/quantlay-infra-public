# vLLM v0.31.0 for DGX Spark (GB10, SM121) with its optional b12x kernels: the extra vllm[b12x] (vLLM's setup.py,
# "b12x": ["b12x==1.3.0"]), which the official image does not install and the llm namespace cannot fetch at start
# (no internet egress). Super runs its MoE and linear layers on them (platform/llm/32-vllm-super.yaml).
#
# b12x 1.3.0 pins nvidia-cutlass-dsl==4.6.2, while this vLLM pins 4.7.1 (FlashInfer and FA4 use it), so b12x goes in
# without its dependencies: vLLM's torch, CUTLASS DSL and TVM FFI stay as vLLM built them. b12x 1.5.0 pins 4.7.1 and
# ships the same modules vLLM imports; set B12X=1.5.0 below if 1.3.0's kernels fail to compile.
#
# CI builds it (.github/workflows/images.yml) on any pull request that changes it, pushing
# registry.local:5000/vllm-b12x:<commit>; pin the digest from the job summary in 32-vllm-super.yaml.
FROM docker.io/vllm/vllm-openai@sha256:843fa4abb90a8df662398956c11e44e89222aa1bdd10008767ce811b7219a31f
ARG B12X=1.3.0
RUN uv pip install --system --no-cache --no-deps "b12x==${B12X}" \
 && python3 -c "import importlib.util as u; assert u.find_spec('b12x'), 'b12x is not installed'"
