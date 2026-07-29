#!/usr/bin/env python3
"""
Style Transfer Benchmark — 7-dimension sequential CoT evaluator
Input:  (content_url, style_url, output_url)
Output: structured JSON with per-dim label + confidence + reasoning
"""

import base64
import json
import mimetypes
import os
import re
import requests

for k in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"]:
    os.environ.pop(k, None)

KAON_KEY = "sk-kaon-5053a159749e4cfa7d98833043cedd441d241a43ee880ac1c1a1f6adb3b5cbf0"
KAON_URL = "https://kaon-router.kaonai.com/v1/chat/completions"
MODEL = "kaon/gemini-3-flash-preview"

# Each entry: dim name, which image(s) to show, CoT prompt
DIMENSIONS = [
    {
        "dim": "art_style",
        "target": "style",
        "prompt": """You are an art historian evaluating style transfer.

Analyze the STYLE IMAGE and classify its artistic movement.

CRITICAL RULE: Base your classification ONLY on low-level physical style markers, NOT on what is depicted. A landscape painting is not automatically "Romantic" because it shows mountains; a portrait is not automatically "Classical" because it shows a face. Ignore the subject matter entirely.

Think step by step:
Step 1 — Texture & Brushwork Analysis (IGNORE what is depicted):
  Describe ONLY the surface texture and stroke application. Are strokes visible, impasto, blended, precise, or chaotic? Is the surface smooth, canvas-like, or heavily layered? Any physical paint buildup or wash transparency?

Step 2 — Structural & Color Geometry:
  How are edges and forms constructed — sharp geometric lines, organic contours, or dissolved into color? Is the palette naturalistic, purely expressive, or symbolic? Is spatial perspective realistic, flattened, or distorted?

Step 3 — Art Movement Classification:
  Based STRICTLY on Step 1 brushwork and Step 2 geometry — NOT the subject — map to ONE L1 label:
   - Classical/Traditional: smooth blending, realistic anatomy, accurate perspective (Renaissance–Romanticism)
   - Impressionist: loose visible strokes capturing light and atmosphere, broken color
   - Expressionist: distorted forms, heavy emotional brushwork, non-naturalistic color
   - Abstract: no representational intent, pure geometry or gestural mark-making
   - East Asian: calligraphic brushwork, ink wash gradients, flat planes, negative space
   - Anime/Manga: cel shading, clean linework, flat fill colors, manga cross-hatching
   - Digital/Contemporary: concept art textures, pixel grids, or perfectly smooth digital gradients
   - Photorealistic: optical realism, no visible medium artifacts

Step 4 — L2 sub-style if applicable (e.g. Post-Impressionism, Baroque, Ukiyo-e).

Output ONLY valid JSON:
{"art_style_l1": "<label>", "art_style_l2": "<label or null>", "confidence": <0.0-1.0>, "reasoning": "<2-3 sentences citing specific texture/stroke evidence>"}""",
    },
    {
        "dim": "technique",
        "target": "style",
        "prompt": """You are an art materials expert specializing in distinguishing physical media from digital reproduction.

Analyze the STYLE IMAGE and classify its rendering technique and medium.

Think step by step:
Step 1 — Substrate & Grain Check:
  Examine the negative space, flat color areas, and edges. Look for PHYSICAL substrate markers:
  - Canvas weave texture visible through paint? → likely Oil Paint
  - Paper texture, bleed halos around wet pigment? → likely Watercolor
  - Uniform, perfectly clean background with no grain? → likely Digital
  Note: compressed JPEG can hide texture; zoom mentally to mid-tones and shadow areas.

Step 2 — Edge & Blending Behavior:
  Examine color transitions closely:
  - Wet-on-wet bleeds, pigment pooling at edges → Watercolor
  - Thick overlapping ridges, visible bristle paths, scumbling → Oil Paint
  - Crisp vector-clean outlines or smooth gradient fills with no physical variation → Digital
  - Ink-wash monochrome with calligraphic sweep → Ink
  - Uniform cross-hatch patterns in grey tones → Pencil/Charcoal

Step 3 — Flaw vs. Perfection Synthesis:
  Physical media contain uneven paint thickness, unpredictable pigment pooling, and substrate irregularities. Digital media show layer blend modes, perfect corrections, and flawless opacity transitions.
  If the image has physical imperfections → physical medium. If it is flawlessly controlled → digital.

Step 4 — Map to ONE label:
   - Oil Paint, Watercolor, Ink, Pencil/Charcoal, Digital Painting, 3D Render, Print, Mixed Media

Output ONLY valid JSON:
{"technique": "<label>", "confidence": <0.0-1.0>, "reasoning": "<2-3 sentences citing specific substrate/edge evidence>"}""",
    },
    {
        "dim": "color_tone",
        "target": "output",
        "prompt": """You are a color theorist.

Analyze the OUTPUT IMAGE (result of style transfer) and classify its dominant color palette.

Think step by step:
1. Identify the dominant hue family across the whole image
2. Assess saturation level (vivid vs subdued)
3. Note any special palette characteristics (complementary contrast, vintage fade, etc.)
4. Choose the single best matching label:
   - Warm Tone: reds, oranges, yellows dominate
   - Cool Tone: blues, greens, purples dominate
   - Pastel: low saturation, high brightness, soft colors
   - High Saturation: vivid, intense, fully saturated colors
   - Muted/Desaturated: grayed-out, subdued, restrained palette
   - Monochrome: single hue or black-and-white only
   - Earth Tone: browns, ochres, terracotta, olive greens
   - Neon/Cyberpunk: high-contrast fluorescent or electric colors
   - Retro/Vintage: faded, aged, film-degraded palette
   - Complementary: strong contrast between opposing hues (e.g. orange + blue)
   - Analogous: harmonious neighboring hues (e.g. blue-green-teal)

Output ONLY valid JSON:
{"color_tone": "<label>", "confidence": <0.0-1.0>, "reasoning": "<2-3 sentences>"}""",
    },
    {
        "dim": "lighting",
        "target": "output",
        "prompt": """You are a cinematographer and lighting expert.

Analyze the OUTPUT IMAGE and classify its lighting condition and atmosphere.

Think step by step:
1. Locate the light source(s) — position, quality, and intensity
2. Assess shadow hardness and contrast ratio (is it dramatic or gentle?)
3. Identify any special lighting effects (volumetric beams, colored gels, silhouette)
4. Choose the single best matching label:
   - Cinematic: high contrast, dramatic, strong narrative mood
   - Soft Light: diffused, gentle gradients, no hard shadow edges
   - Backlit: main light behind the subject, rim lighting or silhouette
   - Dramatic Shadow: strong chiaroscuro, deep cast shadows (Rembrandt-style)
   - Volumetric: visible light beams cutting through atmosphere or fog
   - Flat Light: even, minimal shadow, uniform illumination
   - Neon/Artificial: colored artificial light sources, electric glow
   - Natural/Ambient: daylight or sky light, soft outdoor illumination
   - Low-key: predominantly dark tones, large shadow areas
   - High-key: predominantly bright, airy, minimal shadow

Output ONLY valid JSON:
{"lighting": "<label>", "confidence": <0.0-1.0>, "reasoning": "<2-3 sentences>"}""",
    },
    {
        "dim": "content_type",
        "target": "content",
        "prompt": """You are an art curator cataloging artwork subjects.

Analyze the CONTENT IMAGE and classify its primary subject matter.

Think step by step:
1. Identify the main subject occupying the most visual weight in the frame
2. If people are present, determine whether face/body is the primary focus or part of a scene
3. Note any structural complexity that affects transfer difficulty
4. Choose the single best matching label:
   - Portrait/Face: human face as primary subject, bust or close-up
   - Full-body Figure: complete human body as primary focus
   - Landscape: natural scenery — mountains, fields, forests, sky, sea
   - Cityscape/Architecture: buildings, urban environment, architectural structures
   - Still Life: objects, food, flowers, arranged items, no living subjects
   - Animal/Creature: animals or creatures as the primary subject
   - Abstract/Pattern: no recognizable representational subject
   - Scene with People: people + environment combined, neither dominates alone

Output ONLY valid JSON:
{"content_type": "<label>", "confidence": <0.0-1.0>, "reasoning": "<2-3 sentences>"}""",
    },
    {
        "dim": "realism",
        "target": "output",
        "prompt": """You are a visual arts scholar specializing in representational abstraction.

Analyze the OUTPUT IMAGE and classify where it falls on the realism spectrum.

ANTI-CONFUSION RULE: "High detail" ≠ "Photorealistic". A hyper-detailed anime character with flawless shading is NOT photorealistic. Realism is defined by OPTICAL PHYSICS, not rendering effort.

Think step by step:
Step 1 — Anatomy & Physics Check (Anti-Detail Trap):
  Check whether proportions obey real-world physics:
  - Are eyes, limbs, faces sized as in real life, or stylized (enlarged eyes, exaggerated geometry)?
  - Does gravity, scale, and anatomy match optical reality — or is it intentionally impossible/simplified?
  A heavily rendered but anatomically stylized image (anime, cartoon, fantasy art) CANNOT be Photorealistic.

Step 2 — Optical vs. Illustrative Shading:
  Look for real-world photographic markers:
  - Optical realism: natural depth of field, physically accurate specular highlights, subsurface scattering, real lens characteristics
  - Illustrative shading: cell shading, hard-edge outlines, cross-hatching, impossible colored rim lights, flat fill areas

Step 3 — Realism Placement:
  Based on Step 1 anatomy and Step 2 shading, assign ONE label:
   - Photorealistic: strict optical realism, could pass as a photograph or photographic rendering
   - Semi-realistic: realistic structure + clear artistic stylization (game CG, painted portrait with real anatomy)
   - Stylized: recognizable subjects with intentional visual distortion (Arcane, Ghibli, concept art)
   - Flat/Graphic: 2D design feel, minimal depth, graphic poster or illustrative look
   - Abstract: non-representational or subject unrecognizable

Output ONLY valid JSON:
{"realism": "<label>", "confidence": <0.0-1.0>, "reasoning": "<2-3 sentences citing anatomy/shading evidence>"}""",
    },
    {
        "dim": "transfer_complexity",
        "target": "all",
        "prompt": """You are a style transfer researcher analyzing domain distance and transfer difficulty.

You are given THREE images IN ORDER: CONTENT IMAGE → STYLE IMAGE → OUTPUT IMAGE.

Think step by step:
Step 1 — Textural/Color Domain Gap (Content vs. Style):
  Identify the visual rendering domain of the CONTENT image (e.g. photograph, watercolor, anime illustration, 3D render).
  Identify the visual rendering domain of the STYLE image (same categories).
  Are they adjacent (e.g. oil painting → pastel painting = LOW gap) or distant (e.g. photograph → flat vector illustration = HIGH gap)?
  Rate gap: LOW / MEDIUM / HIGH.

Step 2 — Structural Deformation Requirement:
  To fully achieve the style, how much must the original shapes and spatial layout be transformed?
  - LOW: only color/texture changes, geometry preserved (e.g. photo → impressionist photo)
  - MEDIUM: stylized proportions, simplified forms, some geometric distortion
  - HIGH: fundamental geometric restructuring required (e.g. cubist fragmentation, ink-wash abstraction)

Step 3 — Complexity Classification:
  Combine gap (Step 1) + deformation (Step 2):
  - Same-domain: content and style from the same domain (painting → painting)
  - Cross-domain: content and style from clearly different domains (photo → oil painting) — most common
  - Cross-medium: fundamentally different media across dimensions (2D → 3D render aesthetic)
  - Text-guided: style is generic enough to be described by text alone; no unique reference needed
  - Fine-grained: output shows only partial transfer (e.g. color transferred but not brushwork or structure)

Step 4 — State:
  - realism_gap: direction of abstraction shift (e.g. "Photorealistic → Stylized", "Stylized → Abstract")
  - domain_pair: specific domain names (e.g. "Photograph → Impressionist Oil", "Anime → Chinese Ink Wash")

Output ONLY valid JSON:
{"transfer_complexity": "<label>", "realism_gap": "<string>", "domain_pair": "<string>", "confidence": <0.0-1.0>, "reasoning": "<2-3 sentences citing domain gap and deformation level>"}""",
    },
    {
        "dim": "style_fidelity",
        "target": "all",
        "prompt": """You are a style transfer quality judge evaluating how successfully the style was transferred.

You are given THREE images IN ORDER: CONTENT IMAGE → STYLE IMAGE → OUTPUT IMAGE.

Your job: score how well the OUTPUT captures the STYLE, while preserving the CONTENT.

Think step by step:
Step 1 — Style Capture (does the output look like the style image?):
  Check: brushwork/stroke character, color palette match, texture/medium feel, lighting mood.
  Rate each: fully transferred / partially transferred / not transferred.

Step 2 — Content Preservation (does the output still show the original content?):
  Check: subject identity still recognizable, spatial layout preserved, key structures intact.
  Rate: fully preserved / partially preserved / lost.

Step 3 — Artifact Assessment:
  Are there visible artifacts, color bleeding, structural distortion, or regions where the transfer has clearly failed?
  Rate: none / minor / major.

Step 4 — Fidelity Score (1–5):
  5 = Perfect: style fully transferred, content fully preserved, no artifacts
  4 = Good: strong style transfer, content mostly preserved, minor artifacts
  3 = Acceptable: style partially transferred OR content partially lost, some artifacts
  2 = Poor: style barely visible OR content significantly degraded
  1 = Failed: style not transferred OR content unrecognizable

Also output:
  - style_capture: "full" | "partial" | "none"
  - content_preservation: "full" | "partial" | "lost"
  - artifacts: "none" | "minor" | "major"
  - weakest_dim: which style dimension transferred least (color / texture / structure / lighting)

Output ONLY valid JSON:
{"fidelity_score": <1-5>, "style_capture": "<label>", "content_preservation": "<label>", "artifacts": "<label>", "weakest_dim": "<label>", "confidence": <0.0-1.0>, "reasoning": "<3-4 sentences>"}""",
    },
]


def url_to_data_uri(url: str) -> str:
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            mime = r.headers.get("Content-Type", "image/jpeg").split(";")[0].strip()
            b64 = base64.b64encode(r.content).decode()
            return f"data:{mime};base64,{b64}"
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 429 and attempt < 2:
                import time; time.sleep(5 * (attempt + 1))
                continue
            raise


def build_messages(dim_cfg: dict, content_url: str, style_url: str, output_url: str) -> list:
    target = dim_cfg["target"]
    prompt = dim_cfg["prompt"]

    if target == "style":
        img_urls = [style_url]
        header = "Analyze the following image (STYLE IMAGE):"
    elif target == "content":
        img_urls = [content_url]
        header = "Analyze the following image (CONTENT IMAGE):"
    elif target == "output":
        img_urls = [output_url]
        header = "Analyze the following image (OUTPUT IMAGE — result of style transfer):"
    else:  # all three
        img_urls = [content_url, style_url, output_url]
        header = "The three images in order: CONTENT IMAGE, STYLE IMAGE, OUTPUT IMAGE:"

    content_parts = [{"type": "text", "text": prompt + "\n\n" + header}]
    for url in img_urls:
        data_uri = url_to_data_uri(url)
        content_parts.append({"type": "image_url", "image_url": {"url": data_uri}})

    return [{"role": "user", "content": content_parts}]


def call_vlm(messages: list, timeout: int = 90) -> dict:
    resp = requests.post(
        KAON_URL,
        headers={
            "Authorization": f"Bearer {KAON_KEY}",
            "Content-Type": "application/json",
            "User-Agent": "OpenAI/Python 1.0.0",
        },
        json={
            "model": MODEL,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": 512,
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"]

    match = re.search(r'\{.*\}', raw, re.DOTALL)
    if not match:
        return {"error": "no JSON in response", "raw": raw}
    try:
        return json.loads(match.group())
    except json.JSONDecodeError as e:
        return {"error": str(e), "raw": raw}


def evaluate(pair_id: str, content_url: str, style_url: str, output_url: str) -> dict:
    result = {
        "pair_id": pair_id,
        "content_image": content_url,
        "style_image": style_url,
        "output_image": output_url,
        "dim_results": {},
    }

    for dim_cfg in DIMENSIONS:
        dim = dim_cfg["dim"]
        # transfer_complexity sends 3 images — give it more time
        timeout = 180 if dim_cfg["target"] == "all" else 90
        print(f"  [{dim}] ...", end=" ", flush=True)
        try:
            messages = build_messages(dim_cfg, content_url, style_url, output_url)
            dim_result = call_vlm(messages, timeout=timeout)
        except Exception as e:
            dim_result = {"error": str(e)}
            print(f"ERROR: {e}")
            result["dim_results"][dim] = dim_result
            continue
        result["dim_results"][dim] = dim_result
        label = next((v for k, v in dim_result.items() if k not in ("confidence", "reasoning", "error", "raw")), "?")
        conf = dim_result.get("confidence", "?")
        print(f"{label} (conf={conf})")

    # aggregate into final schema
    dr = result["dim_results"]
    result["style_tags"] = {
        "art_style_l1": dr.get("art_style", {}).get("art_style_l1"),
        "art_style_l2": dr.get("art_style", {}).get("art_style_l2"),
        "technique":    dr.get("technique", {}).get("technique"),
        "color_tone":   dr.get("color_tone", {}).get("color_tone"),
        "lighting":     dr.get("lighting", {}).get("lighting"),
        "realism":      dr.get("realism", {}).get("realism"),
    }
    result["content_tags"] = {
        "content_type": dr.get("content_type", {}).get("content_type"),
    }
    result["transfer_tags"] = {
        "transfer_complexity": dr.get("transfer_complexity", {}).get("transfer_complexity"),
        "realism_gap":         dr.get("transfer_complexity", {}).get("realism_gap"),
        "domain_pair":         dr.get("transfer_complexity", {}).get("domain_pair"),
    }
    sf = dr.get("style_fidelity", {})
    result["fidelity"] = {
        "score":               sf.get("fidelity_score"),
        "style_capture":       sf.get("style_capture"),
        "content_preservation":sf.get("content_preservation"),
        "artifacts":           sf.get("artifacts"),
        "weakest_dim":         sf.get("weakest_dim"),
    }

    return result


if __name__ == "__main__":
    # pilot: portrait content, impressionist style
    result = evaluate(
        pair_id="ST_00001",
        content_url="https://images.unsplash.com/photo-1544005313-94ddf0286df2?w=400",
        style_url="https://images.unsplash.com/photo-1579783902614-a3fb3927b6a5?w=400",
        output_url="https://images.unsplash.com/photo-1544005313-94ddf0286df2?w=400",
    )

    print("\n=== FINAL RESULT ===")
    print(json.dumps(result, indent=2, ensure_ascii=False))

    out_path = os.path.join(os.path.dirname(__file__), "pilot_result.json")
    with open(out_path, "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"\nSaved → {out_path}")
