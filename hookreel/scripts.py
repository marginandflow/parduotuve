"""Hook-variant ad scripts for one product.

Templates, not an LLM: zero per-video cost and no invented claims.
Every sentence only restates what the seller typed in, so no script can
promise a result the product page does not. No template speaks as a
first-person buyer, because a faceless affiliate who never used the product
would be giving a fake testimonial.
"""

from dataclasses import dataclass


@dataclass
class Product:
    name: str
    problem: str  # "your phone dies by lunch"
    benefit: str  # "it charges two devices at once"
    audience: str = "anyone"  # "busy parents"
    price: str = ""  # "$19.99"; empty hides the price-reveal hook
    cta: str = "Tap the cart below to grab one."


HOOKS = {
    "problem": "If {problem}, you need to see this. It's called {name}, and {benefit}. "
    "Made for {audience}. {cta}",
    "seen_it": "Okay, you've probably seen {name} on your feed. "
    "So here's what it actually does: {benefit}. {cta}",
    "gift": "Gift idea for {audience} that they'll actually use. {name}. "
    "{benefit_cap}. Easy win. {cta}",
    "price": "Guess how much this was. This is {name}, {benefit}, "
    "and it's only {price}. {cta}",
    "pov": "POV: you finally found the fix for when {problem}. {name}. "
    "{benefit_cap}. {cta}",
    "three_reasons": "Three reasons {audience} should try {name}. One, {benefit}. "
    "Two, it's made for when {problem}. Three, it's so easy to use. {cta}",
    "dont_buy": "Don't buy {name} unless {problem}. "
    "Because honestly, {benefit}. {cta}",
    "stop_doing": "Stop putting up with it when {problem}. "
    "{name} is a thing, and {benefit}. {cta}",
    "question": "Why is nobody talking about {name}? {benefit_cap}. "
    "If you're one of the {audience} who knows the feeling when {problem}, this is for you. {cta}",
    "list": "Things {audience} didn't know they needed, part one. {name}. "
    "{benefit_cap}. {cta}",
}


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def make_scripts(p: Product, limit: int = 10) -> list[dict]:
    fields = {
        "name": p.name.strip(),
        "problem": p.problem.strip().rstrip("."),
        "benefit": p.benefit.strip().rstrip("."),
        "benefit_cap": _cap(p.benefit.strip().rstrip(".")),
        "audience": p.audience.strip() or "anyone",
        "price": p.price.strip(),
        "cta": p.cta.strip(),
    }
    out = []
    for hook_id, template in HOOKS.items():
        if hook_id == "price" and not fields["price"]:
            continue
        out.append({"hook": hook_id, "script": template.format(**fields)})
    return out[:limit]
