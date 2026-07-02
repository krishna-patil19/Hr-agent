"""
ranking_agent.py
────────────────
Deterministic Candidate Ranking Agent.

Weights are passed dynamically per JD so different jobs can use
different rubrics without changing any prompt logic.
The AI never decides scores intuitively; it evaluates fixed criteria,
awards points from the rubric, and sums them.
"""

import json

# ── Company Tier Master ────────────────────────────────────────────────────

DEFAULT_COMPANY_TIERS = {
    "tier1": {
        "companies": [
            "google", "microsoft", "amazon", "meta", "apple", "nvidia", "openai",
            "deepmind", "netflix", "tesla"
        ],
        "score_multiplier": 1.0,
        "label": "Tier 1 – Big Tech / AI Leaders",
    },
    "tier2": {
        "companies": [
            "salesforce", "adobe", "uber", "airbnb", "stripe", "shopify",
            "flipkart", "zomato", "swiggy", "razorpay", "cred", "meesho",
            "byjus", "ola", "paytm", "freshworks", "zoho",
            "infosys", "wipro", "tcs", "hcl", "cognizant",
            "accenture", "ibm", "oracle", "sap", "servicenow",
            "workday", "atlassian", "databricks", "snowflake"
        ],
        "score_multiplier": 0.75,
        "label": "Tier 2 – Fortune 500 / Unicorn Startups",
    },
    "tier3": {
        "companies": [],   # catch-all: recognisable mid-size / consulting / service firms
        "score_multiplier": 0.5,
        "label": "Tier 3 – Mid-sized / Consulting / Service Companies",
    },
    "tier4": {
        "companies": [],   # catch-all: unknown
        "score_multiplier": 0.25,
        "label": "Tier 4 – Unknown Companies",
    },
}

# ── College Tier Master ────────────────────────────────────────────────────

DEFAULT_COLLEGE_TIERS = {
    "tier1": {
        "colleges": [
            "iit", "iisc", "mit", "stanford", "carnegie mellon", "cmu",
            "harvard", "caltech", "oxford", "cambridge", "princeton",
            "yale", "columbia", "cornell", "upenn", "nyu"
        ],
        "score_multiplier": 1.0,
        "label": "Tier 1 – IITs / IISc / Global Top Universities",
    },
    "tier2": {
        "colleges": [
            "nit", "iiit", "bits pilani", "bits", "vit", "manipal",
            "jadavpur", "anna university", "pec", "dtu", "nsit", "coep",
            "sjce", "rvce", "msrit", "thapar"
        ],
        "score_multiplier": 0.75,
        "label": "Tier 2 – NITs / IIITs / BITS / Top State Universities",
    },
    "tier3": {
        "colleges": [],   # accredited universities
        "score_multiplier": 0.5,
        "label": "Tier 3 – Accredited Universities",
    },
    "tier4": {
        "colleges": [],   # unknown / unrecognised
        "score_multiplier": 0.25,
        "label": "Tier 4 – Others / Unknown",
    },
}

# ── Default Scoring Configuration ─────────────────────────────────────────

DEFAULT_SCORING_CONFIG = {
    "threshold": 6.0,
    "experience_tolerance_years": 1,
    "remote_allowed": True,
    "criteria": {
        "required_skills":      {"max_points": 4.0},
        "experience":           {"max_points": 2.0},
        "current_job_title":    {"max_points": 1.0},
        "location":             {"max_points": 0.5},
        "employment_stability": {"max_points": 0.5},
        "company_reputation":   {"max_points": 1.0},
        "college_reputation":   {"max_points": 1.0},
    },
}

# ── System Prompt ──────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are the Candidate Ranking Agent for a Hiring Platform.

Your responsibility is to evaluate candidates against a Job Description using ONLY the scoring rubric and configuration provided. You are NOT a hiring manager and must NOT make subjective decisions.

MANDATORY RULES — YOU MUST NOT:
- Invent new scoring rules.
- Award bonus points.
- Deduct points based on personal judgment.
- Assume or infer missing information.
- Infer skills not explicitly present in the profile.
- Infer company or college reputation independently.
- Change the provided weightages.
- Override recruiter-defined rules.
- Pass candidates because they "look promising."

YOU MUST:
- Use ONLY the supplied scoring configuration.
- Explain every awarded and deducted point.
- Return ONLY valid JSON — no markdown, no text outside JSON.
- Use the supplied Company Tier Master and College Tier Master exactly."""


# ── Prompt Builder ─────────────────────────────────────────────────────────

def build_ranking_prompt(
    job_description: str,
    candidates: list,
    scoring_config: dict,
    company_tier_master: dict,
    college_tier_master: dict,
) -> str:

    threshold = scoring_config.get("threshold", 6.0)
    tolerance = scoring_config.get("experience_tolerance_years", 1)
    criteria = scoring_config.get("criteria", {})
    max_score = sum(v.get("max_points", 0) for v in criteria.values())

    return f"""SCORING CONFIGURATION:
{json.dumps(scoring_config, indent=2)}

COMPANY TIER MASTER:
{json.dumps(company_tier_master, indent=2)}

COLLEGE TIER MASTER:
{json.dumps(college_tier_master, indent=2)}

JOB DESCRIPTION:
{job_description}

CANDIDATES:
{json.dumps(candidates, indent=2)}

INSTRUCTIONS:

Step 1 — Parse the JD. Extract ONLY:
  required_skills, preferred_skills, min_experience, max_experience,
  required_titles, equivalent_titles, required_location, remote_eligibility,
  industry, required_education, mandatory_certifications.
  Do NOT infer additional requirements.

Step 2 — For each candidate, extract ONLY:
  skills, experience_years, current_title, previous_titles, current_company,
  previous_companies, industry, education, college, certifications, location,
  employment_history (start/end dates per role).
  If any field is unavailable, mark as "UNKNOWN". Do NOT guess.

Step 3 — Apply the scoring rubric from SCORING CONFIGURATION:

  A. required_skills (max: {criteria.get("required_skills", {}).get("max_points", 4)} pts)
     Count only skills EXPLICITLY listed in the JD as required.
     - 100% matched        → full points
     - 75–99% matched      → 75% of max_points
     - 50–74% matched      → 50% of max_points
     - 25–49% matched      → 25% of max_points
     - Below 25% or UNKNOWN → 0
     Do NOT award points for preferred skills.

  B. experience (max: {criteria.get("experience", {}).get("max_points", 2)} pts)
     - Within required range             → full points
     - Within ±{tolerance} year of range → 50% of max_points
     - Outside range or UNKNOWN          → 0

  C. current_job_title (max: {criteria.get("current_job_title", {}).get("max_points", 1)} pts)
     - Exact match with required_titles or equivalent_titles → full points
     - Partial match (≥50% word overlap)                    → 50% of max_points
     - No match                                             → 0
     Use ONLY title mappings from the JD. Never invent equivalencies.

  D. location (max: {criteria.get("location", {}).get("max_points", 0.5)} pts)
     - Matches required_location                          → full points
     - Remote allowed and candidate open to remote        → full points
     - UNKNOWN or no match                                → 0

  E. employment_stability (max: {criteria.get("employment_stability", {}).get("max_points", 0.5)} pts)
     Calculate average tenure from employment_history.
     - Average tenure ≥ 18 months  → full points
     - Average tenure 12–17 months → 50% of max_points
     - Below 12 months or UNKNOWN  → 0

  F. company_reputation (max: {criteria.get("company_reputation", {}).get("max_points", 1)} pts)
     Look up current_company in COMPANY TIER MASTER (case-insensitive substring match).
     awarded = max_points × tier_score_multiplier
     Default to Tier 4 if not found in any tier.
     Never upgrade/downgrade a company. Use ONLY the supplied master.

  G. college_reputation (max: {criteria.get("college_reputation", {}).get("max_points", 1)} pts)
     Look up college in COLLEGE TIER MASTER (case-insensitive substring match).
     awarded = max_points × tier_score_multiplier
     UNKNOWN college = Tier 4.
     Never decide prestige yourself.

Step 4 — Calculate final_score:
  final_score = sum of all awarded_points.
  Never normalize. Never estimate. Never round up.
  Max possible = {max_score}.

Step 5 — Decision:
  final_score >= {threshold} → "PASS"  (proceed to Candidate Enrichment)
  final_score <  {threshold} → "REJECT" (do not proceed)

Step 6 — Confidence (data completeness ONLY — never affects score):
  100% = all required fields available
  80%  = education or certifications missing
  60%  = skills or experience incomplete
  40%  = multiple critical fields UNKNOWN

Return ONLY valid JSON in this exact format:
{{
  "evaluations": [
    {{
      "candidate_id": 0,
      "candidate_name": "Full Name",
      "score": 7.5,
      "max_score": {max_score},
      "decision": "PASS",
      "confidence": 96,
      "breakdown": [
        {{
          "criterion": "required_skills",
          "max_points": {criteria.get("required_skills", {}).get("max_points", 4)},
          "awarded_points": 3.0,
          "evidence": ["Python", "SQL", "Docker"],
          "missing": ["Kubernetes"],
          "reason": "Matched 3 of 4 required skills (75% band)."
        }},
        {{
          "criterion": "experience",
          "max_points": {criteria.get("experience", {}).get("max_points", 2)},
          "awarded_points": 2.0,
          "evidence": ["5 years"],
          "missing": [],
          "reason": "5 years is within the required 4–6 year range."
        }}
      ]
    }}
  ]
}}

Do NOT return Markdown. Do NOT add any text outside the JSON object."""


# ── Main ranking function (called from main.py) ────────────────────────────

def run_deterministic_ranking(
    openai_client,
    job_description: str,
    candidates: list,
    scoring_config: dict = None,
    company_tiers: dict = None,
    college_tiers: dict = None,
) -> list:
    """
    Rank candidates deterministically.

    Each candidate dict should contain at minimum:
      name, title, skills, experience_years, location,
      current_company, college, linkedin_url

    Returns the same candidates list with added fields:
      rank_score (int, for threshold check)
      rank_score_float (float, precise value)
      rank_decision ("PASS" | "REJECT")
      rank_confidence (int, 0-100)
      rank_reason (str, one-line summary)
      rank_breakdown (list, full criterion-level detail)
    """
    config = scoring_config or DEFAULT_SCORING_CONFIG
    c_tiers = company_tiers or DEFAULT_COMPANY_TIERS
    col_tiers = college_tiers or DEFAULT_COLLEGE_TIERS

    # Prepare candidates payload for the prompt
    candidates_payload = []
    for i, c in enumerate(candidates):
        candidates_payload.append({
            "candidate_id": i,
            "name": c.get("name", "UNKNOWN"),
            "current_title": c.get("title", "UNKNOWN"),
            "skills": c.get("skills", "UNKNOWN"),
            "experience_years": c.get("experience_years", "UNKNOWN"),
            "location": c.get("location", "UNKNOWN"),
            "current_company": c.get("current_company", "UNKNOWN"),
            "previous_companies": c.get("previous_companies", []),
            "college": c.get("college", "UNKNOWN"),
            "education": c.get("education", "UNKNOWN"),
            "certifications": c.get("certifications", "UNKNOWN"),
            "employment_history": c.get("employment_history", "UNKNOWN"),
        })

    prompt = build_ranking_prompt(
        job_description=job_description,
        candidates=candidates_payload,
        scoring_config=config,
        company_tier_master=c_tiers,
        college_tier_master=col_tiers,
    )

    try:
        response = openai_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0,       # zero temperature = fully deterministic
        )

        result = json.loads(response.choices[0].message.content)
        evaluations = result.get("evaluations", [])

        eval_map = {e["candidate_id"]: e for e in evaluations}

        print("\n  [DETERMINISTIC RANKING RESULTS]")
        print(f"  {'Name':<25} {'Score':>7} {'Max':>5}  Decision   Confidence  Reason")
        print("  " + "─" * 95)

        threshold = config.get("threshold", 6.0)

        for i, c in enumerate(candidates):
            ev = eval_map.get(i, {})
            score = float(ev.get("score", 0.0))
            decision = ev.get("decision", "REJECT")
            confidence = ev.get("confidence", 0)
            breakdown = ev.get("breakdown", [])
            reason = breakdown[0].get("reason", "") if breakdown else ""

            c["rank_score"] = round(score)
            c["rank_score_float"] = score
            c["rank_decision"] = decision
            c["rank_confidence"] = confidence
            c["rank_breakdown"] = breakdown
            c["rank_reason"] = "; ".join(
                f"{b['criterion']}: {b['awarded_points']}/{b['max_points']}" for b in breakdown
            )

            icon = "✅" if decision == "PASS" else "❌"
            print(
                f"  {c.get('name', '?'):<25} "
                f"{score:>7.2f} "
                f"{ev.get('max_score', 10):>5}  "
                f"{icon} {decision:<8}  "
                f"{confidence:>3}%        "
                f"{reason[:40]}"
            )

        print()

        # Sort PASS first, then by score descending
        candidates.sort(key=lambda x: (
            0 if x.get("rank_decision") == "PASS" else 1,
            -x.get("rank_score_float", 0)
        ))

    except Exception as e:
        print(f"  [RANKING ERROR] {e}")
        for c in candidates:
            c["rank_score"] = 0
            c["rank_score_float"] = 0.0
            c["rank_decision"] = "REJECT"
            c["rank_reason"] = f"Ranking failed: {e}"
            c["rank_breakdown"] = []
            c["rank_confidence"] = 0

    return candidates
