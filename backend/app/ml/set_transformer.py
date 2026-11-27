"""Optional Set Transformer candidate.

PyTorch is intentionally optional. The alpha API and all mandatory baselines
must run on CPU without importing this module or requiring a GPU.
"""

try:
    import torch
    from torch import nn
except ImportError:  # pragma: no cover - exercised only when the optional extra is absent
    torch = None
    nn = None


TORCH_AVAILABLE = torch is not None


if TORCH_AVAILABLE:

    class SetTransformer(nn.Module):
        def __init__(
            self,
            operator_vocab_size: int,
            context_features: int,
            hidden_dim: int = 96,
            output_dim: int = 32,
            dropout: float = 0.1,
        ) -> None:
            super().__init__()
            self.embedding = nn.Embedding(operator_vocab_size, hidden_dim, padding_idx=0)
            self.context = nn.Linear(context_features, hidden_dim)
            encoder_layer = nn.TransformerEncoderLayer(
                d_model=hidden_dim,
                nhead=4,
                dim_feedforward=hidden_dim * 2,
                dropout=dropout,
                batch_first=True,
            )
            self.encoder = nn.TransformerEncoder(encoder_layer, num_layers=2)
            self.pool = nn.Sequential(
                nn.LayerNorm(hidden_dim),
                nn.Linear(hidden_dim, output_dim),
                nn.GELU(),
            )

        def forward(self, operator_ids, context):
            # No positional embedding: permuting the five operators must not alter the output.
            tokens = self.embedding(operator_ids)
            context_token = self.context(context).unsqueeze(1)
            encoded = self.encoder(torch.cat([context_token, tokens], dim=1))
            return self.pool(encoded[:, 1:, :].mean(dim=1))

else:

    class SetTransformer:  # type: ignore[no-redef]
        def __init__(self, *_args, **_kwargs) -> None:
            raise RuntimeError("PyTorch optional extra is not installed")
