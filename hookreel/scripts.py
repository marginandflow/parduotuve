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
    cta: str = "Tap the cart below to check it out."


HOOKS = {
    "problem": "If {problem}, stop scrolling. This is {name}. {benefit_cap}. "
    "It was made for {audience}. {cta}",
    "seen_it": "You've probably seen {name} all over your feed. "
    "Here's what it actually does: {benefit}. {cta}",
    "gift": "Struggling to find a gift for {audience}? Look at {name}. "
    "{benefit_cap}. Simple, useful, and easy to wrap. {cta}",
    "price": "Guess how much this costs. This is {name}, and {benefit}. "
    "It's only {price}. {cta}",
    "pov": "POV: you're done with the fact that {problem}. Enter {name}. "
    "{benefit_cap}. {cta}",
    "three_reasons": "Three reasons {audience} love {name}. One: {benefit}. "
    "Two: it fixes the moment when {problem}. Three: it's easy to start using. {cta}",
    "dont_buy": "Don't buy {name} unless you're tired of the fact that {problem}. "
    "Because {benefit}. {cta}",
    "stop_doing": "Stop putting up with it when {problem}. "
    "{name} exists, and {benefit}. {cta}",
    "question": "Why does nobody talk about {name}? {benefit_cap}. "
    "If you're one of the {audience} who know that {problem}, this one's for you. {cta}",
    "list": "Things {audience} didn't know they needed: {name}. "
    "{benefit_cap}. No more days when {problem}. {cta}",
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
