"""Shared topics and signed base weights for Filing Desk event score v1."""

# Opposite revisions to the same subject replace one another. Independent topics add.
RULES = {
    "guidance_up": ("revenue_guidance", 8), "guidance_down": ("revenue_guidance", -8),
    "dividend_up": ("dividend", 4), "dividend_down": ("dividend", -4),
    "buyback": ("buyback", 4), "contract_award": ("contract", 3),
    "fda_approval": ("fda_decision", 5), "fda_rejection": ("fda_decision", -5),
    "bankruptcy": ("bankruptcy", -10),
    "delisting": ("delisting", -6),
}
