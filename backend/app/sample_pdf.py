"""Generates a clean, multi-page sample scientific paper PDF using PyMuPDF Story
for instant offline testing and demonstration of Research Assistant."""

from __future__ import annotations

import io
import pymupdf

_SAMPLE_HTML = """
<!DOCTYPE html>
<html>
<head>
<style>
  body {
    font-family: Times-Roman, serif;
    font-size: 10.5pt;
    line-height: 1.48;
    color: #18181b;
  }
  h1 {
    font-size: 16pt;
    text-align: center;
    margin-bottom: 4pt;
    font-weight: bold;
  }
  .authors {
    text-align: center;
    font-size: 10pt;
    color: #3f3f46;
    margin-bottom: 14pt;
  }
  .abstract-box {
    margin: 0 22pt 14pt 22pt;
    font-size: 9.8pt;
  }
  .abstract-title {
    font-weight: bold;
    text-align: center;
    margin-bottom: 4pt;
  }
  h2 {
    font-size: 12pt;
    margin-top: 14pt;
    margin-bottom: 5pt;
    font-weight: bold;
  }
  p {
    margin-top: 0;
    margin-bottom: 8pt;
    text-align: justify;
  }
  .eq {
    text-align: center;
    margin: 9pt 0;
    font-size: 10.8pt;
  }
  i {
    font-style: italic;
  }
  sub {
    font-size: 72%;
  }
</style>
</head>
<body>
  <h1>Adaptive Temperature Scaling in Sparse Attention Transformers</h1>
  <div class="authors">A. Rivera, M. Chen, and S. Patel — Institute for Machine Intelligence</div>

  <div class="abstract-box">
    <div class="abstract-title">Abstract</div>
    <p>
      Modern sequence models rely heavily on scaled dot-product attention, yet fixed scaling factors
      can cause entropy collapse as context length grows. In this paper, we introduce an adaptive
      formulation that modulates attention sharpness using a learned temperature schedule and sparse
      regularization. We evaluate our method across long-context reasoning benchmarks and observe
      consistent improvements in stability and perplexity.
    </p>
  </div>

  <h2>1. Introduction and Problem Setup</h2>
  <p>
    Consider an autoregressive language model operating over an input sequence of length <i>n</i>.
    Let <i>X</i> be the input embedding matrix of token representations, and let <i>θ</i> denote the
    complete vector of learnable model parameters. The model consists of a stack of transformer blocks
    with the number of layers <i>L</i> and the number of attention heads <i>h</i>.
  </p>
  <p>
    Each token representation has the hidden dimension <i>d<sub>m</sub></i>. During training, we optimize
    the parameters <i>θ</i> using stochastic gradient descent with the learning rate <i>η</i> and
    the batch size <i>B</i>. To prevent overfitting on long sequences, we apply a regularization
    coefficient <i>λ</i> to the attention weights.
  </p>

  <h2>2. Scaled Dot-Product Attention</h2>
  <p>
    Following the standard transformer formulation [1], given the input matrix <i>X</i>, each attention
    head computes queries (<i>Q</i>), keys (<i>K</i>), and values (<i>V</i>) via linear projections:
  </p>
  <div class="eq">
    <i>Q</i> = <i>X</i> <i>W<sub>Q</sub></i> , &nbsp;&nbsp;
    <i>K</i> = <i>X</i> <i>W<sub>K</sub></i> , &nbsp;&nbsp;
    <i>V</i> = <i>X</i> <i>W<sub>V</sub></i> &nbsp;&nbsp;&nbsp;&nbsp; (1)
  </div>
  <p>
    where <i>W<sub>Q</sub></i>, <i>W<sub>K</sub></i>, and <i>W<sub>V</sub></i> are learned projection matrices
    for each head. We define the scaled similarity function <i>Score</i>(<i>Q</i>, <i>K</i>) and normalized
    attention weights as:
  </p>
  <div class="eq">
    <i>Score</i>(<i>Q</i>, <i>K</i>) = <i>Q</i> <i>K</i><sup>T</sup> / (<i>τ</i> √<i>d<sub>k</sub></i>) &nbsp;&nbsp;&nbsp;&nbsp; (2)
  </div>
  <div class="eq">
    <i>A</i> = softmax( <i>Score</i>(<i>Q</i>, <i>K</i>) ) &nbsp;&nbsp;&nbsp;&nbsp; (3)
  </div>
  <p>
    where <i>d<sub>k</sub></i> is the dimension of the key vectors, <i>τ</i> denotes the adaptive
    temperature scalar, and <i>A</i> represents the normalized attention weight matrix.
  </p>
  <p>
    Notice that in Eq. (2) and Eq. (3), when <i>τ</i> increases, the distribution in <i>A</i> becomes
    smoother across all <i>n</i> positions, whereas smaller values of <i>τ</i> concentrate probability
    mass onto a few tokens. Because <i>Q</i> and <i>K</i> have inner dimension <i>d<sub>k</sub></i>,
    evaluating <i>Score</i> stabilizes the variance of dot products even when <i>d<sub>m</sub></i> is large.
  </p>

  <h2>3. Optimization Objective and Sparse Regularization</h2>
  <p>
    To encourage interpretable routing across all <i>L</i> layers and <i>h</i> heads, we augment the
    standard cross-entropy objective with an entropy penalty. We denote the total training loss by
    <i>J</i> and define <i>H</i> as the Shannon entropy of the attention distribution <i>A</i>:
  </p>
  <div class="eq">
    <i>J</i>(<i>θ</i>) = <i>L<sub>ce</sub></i>(<i>θ</i>) + <i>λ</i> <i>H</i>(<i>A</i>) &nbsp;&nbsp;&nbsp;&nbsp; (4)
  </div>
  <p>
    where <i>L<sub>ce</sub></i> is the token-level cross-entropy loss. At optimization step <i>t</i>,
    the parameter update from Equation (4) is governed by the learning rate <i>η</i> and the gradient
    of <i>J</i> with respect to <i>θ</i>:
  </p>
  <div class="eq">
    <i>θ<sub>t</sub></i> = <i>θ</i> − <i>η</i> ∇<i>J</i>(<i>θ</i>) &nbsp;&nbsp;&nbsp;&nbsp; (5)
  </div>
  <p>
    Here, <i>θ<sub>t</sub></i> denotes the updated parameter vector at step <i>t</i>. In practice,
    we compute gradients over mini-batches of size <i>B</i> using Eq. (5) and anneal <i>η</i> using
    cosine decay. We also introduce the dropout probability <i>p</i> inside each projection in Eq. (1)
    (<i>W<sub>Q</sub></i>, <i>W<sub>K</sub></i>, and <i>W<sub>V</sub></i>) to further regularize training.
  </p>

  <h2>4. Theoretical Convergence Bound</h2>
  <p>
    We now analyze the convergence of our adaptive scheme under mild smoothness assumptions.
    Let <i>β</i> denote the Lipschitz smoothness constant of the objective <i>J</i>, and let
    <i>σ</i> represent the upper bound on stochastic gradient variance.
  </p>
  <p>
    Assuming the learning rate <i>η</i> satisfies <i>η</i> ≤ 1 / <i>β</i>, the expected gradient norm
    after <i>T</i> optimization steps decreases proportionally to <i>σ</i> / √(<i>B</i> <i>T</i>),
    where <i>T</i> is the total number of training iterations. Choosing a moderate regularization
    coefficient <i>λ</i> preserves smoothness <i>β</i> while reducing the entropy <i>H</i> of <i>A</i>.
  </p>

  <h2>5. Experimental Results</h2>
  <p>
    We evaluate our architecture with <i>L</i> = 24 layers, <i>h</i> = 16 heads, hidden dimension
    <i>d<sub>m</sub></i> = 1024, and key dimension <i>d<sub>k</sub></i> = 64 across sequence lengths
    up to <i>n</i> = 32768. We set the batch size <i>B</i> = 64, dropout probability <i>p</i> = 0.1,
    and sweep <i>λ</i> ∈ {0.001, 0.01, 0.05}.
  </p>
  <p>
    Across all benchmarks, adaptive scaling of <i>τ</i> reduces perplexity by 6.4% relative to
    fixed-temperature baselines [1, 2] while keeping the cross-entropy loss <i>L<sub>ce</sub></i> stable
    throughout all <i>T</i> iterations. Furthermore, inspecting <i>θ<sub>t</sub></i> confirms that
    gradients remain well-conditioned under variance bound <i>σ</i> and smoothness constant <i>β</i> [3],
    validating our theoretical analysis for both <i>Q</i>, <i>K</i>, <i>V</i> projections and the
    overall loss <i>J</i>.
  </p>

  <h2>References</h2>
  <p>[1] A. Vaswani, N. Shazeer, N. Parmar, J. Uszkoreit, L. Jones, A. N. Gomez, L. Kaiser, and I. Polosukhin. Attention Is All You Need. Advances in Neural Information Processing Systems (NeurIPS), 2017.</p>
  <p>[2] I. Beltagy, M. E. Peters, and A. Cohan. Longformer: The Long-Document Transformer. arXiv preprint arXiv:2004.05150, 2020.</p>
  <p>[3] Y. Nesterov. Introductory Lectures on Convex Optimization: A Basic Course. Springer Science &amp; Business Media, 2004.</p>
</body>
</html>
"""

_CACHED_SAMPLE_PDF: bytes | None = None


def get_sample_pdf_bytes() -> bytes:
    """Render and cache the built-in multi-page sample scientific paper PDF."""
    global _CACHED_SAMPLE_PDF
    if _CACHED_SAMPLE_PDF is not None:
        return _CACHED_SAMPLE_PDF

    story = pymupdf.Story(html=_SAMPLE_HTML)
    mediabox = pymupdf.paper_rect("letter")
    where = mediabox + (54, 54, -54, -54)

    out_stream = io.BytesIO()
    writer = pymupdf.DocumentWriter(out_stream)
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()

    _CACHED_SAMPLE_PDF = out_stream.getvalue()
    return _CACHED_SAMPLE_PDF
