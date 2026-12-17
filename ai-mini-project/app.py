import json
import os
from typing import Any

from groq import Groq
import pandas as pd
import streamlit as st

CATEGORIES = [
    "Politics",
    "Business",
    "Tech",
    "Sports",
    "Science",
    "Entertainment",
    "Other",
]
DEFAULT_MODEL = "openai/gpt-oss-20b"
BATCH_SIZE = 10
REQUIRED_COLUMNS = ["headline_id", "published_at", "source", "headline", "snippet"]


def get_groq_api_key() -> str | None:
    try:
        if "GROQ_API_KEY" in st.secrets and st.secrets["GROQ_API_KEY"]:
            return str(st.secrets["GROQ_API_KEY"]).strip()
    except Exception:
        pass
    env_key = os.getenv("GROQ_API_KEY")
    return env_key.strip() if env_key else None


def load_and_validate_csv(uploaded_file) -> tuple[pd.DataFrame | None, str | None]:
    try:
        df = pd.read_csv(uploaded_file)
    except pd.errors.EmptyDataError:
        return None, "The uploaded CSV file is empty."
    except Exception as exc:
        return None, f"Could not parse CSV file: {exc}"

    if df.empty:
        return None, "The uploaded CSV contains zero rows."

    missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return None, f"Missing required column(s): {', '.join(missing_cols)}"

    df = df.copy()
    df["headline_id"] = df["headline_id"].astype(str).str.strip()
    df["headline"] = df["headline"].astype(str).str.strip()
    df["snippet"] = df["snippet"].fillna("").astype(str).str.strip()

    if (df["headline_id"] == "").any() or (df["headline"] == "").any():
        return None, "Some rows have empty `headline_id` or `headline` values."

    before_dedup = len(df)
    df = df.drop_duplicates(subset=["headline"], keep="first").reset_index(drop=True)
    removed_dupes = before_dedup - len(df)

    if df.empty:
        return None, "No valid headlines remain after cleaning."

    info_msg = (
        f"Loaded {before_dedup} rows; removed {removed_dupes} duplicate headline(s). "
        f"{len(df)} unique headlines ready."
    )
    return df, info_msg


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _parse_json_payload(payload: Any) -> Any:
    current = payload
    for _ in range(5):
        if not isinstance(current, str):
            break
        cleaned = _strip_code_fences(current)
        if not cleaned:
            raise ValueError("Model returned an empty JSON string.")
        try:
            current = json.loads(cleaned)
        except json.JSONDecodeError:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                current = json.loads(cleaned[start : end + 1])
            else:
                raise
    return current


def call_groq_json(client: Groq, model: str, system_prompt: str, user_prompt: str) -> dict[str, Any]:
    response = client.chat.completions.create(
        model=model,
        temperature=0.1,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    content = response.choices[0].message.content
    if not content:
        raise ValueError("Groq returned an empty response.")

    parsed = _parse_json_payload(content)
    if isinstance(parsed, list):
        return {"items": parsed, "sentences": parsed}
    if not isinstance(parsed, dict):
        raise ValueError("Model did not return a JSON object.")
    return parsed


def categorize_batch(client: Groq, model: str, batch_df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    compact_records = batch_df[["headline_id", "headline", "snippet"]].to_dict(orient="records")

    system_prompt = (
        "You are a precise news classification assistant. "
        f"Classify each item into strictly one of: {', '.join(CATEGORIES)}. "
        "Also detect if the headline is clickbait (exaggerated curiosity gap, sensational hook, "
        "or withholding key facts) and give a concise, neutral reason if true. "
        "Return ONLY valid JSON matching: "
        '\'{"items": [{"headline_id": "...", "category": "...", "is_clickbait": true/false, "clickbait_reason": "..."}]}\''
    )
    user_prompt = json.dumps({"headlines": compact_records}, ensure_ascii=False)

    data = _parse_json_payload(call_groq_json(client, model, system_prompt, user_prompt))
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError("Invalid categorization structure returned by model.")

    parsed_map: dict[str, dict[str, Any]] = {}
    for row in items:
        if not isinstance(row, dict):
            continue
        hid = str(row.get("headline_id", "")).strip()
        if not hid:
            continue
        cat = str(row.get("category", "Other")).strip()
        if cat not in CATEGORIES:
            cat = "Other"
        is_cb = bool(row.get("is_clickbait", False))
        reason = str(row.get("clickbait_reason", "")).strip() if is_cb else ""
        parsed_map[hid] = {
            "category": cat,
            "is_clickbait": is_cb,
            "clickbait_reason": reason,
        }

    if not parsed_map:
        raise ValueError("No valid categorized items returned by model.")
    return parsed_map


def categorize_headlines(client: Groq, model: str, df: pd.DataFrame) -> pd.DataFrame:
    combined_map: dict[str, dict[str, Any]] = {}
    for start in range(0, len(df), BATCH_SIZE):
        batch_df = df.iloc[start : start + BATCH_SIZE]
        batch_map = categorize_batch(client, model, batch_df)
        combined_map.update(batch_map)

    out = df.copy()
    out["category"] = out["headline_id"].map(
        lambda x: combined_map.get(x, {}).get("category", "Other")
    )
    out["is_clickbait"] = out["headline_id"].map(
        lambda x: bool(combined_map.get(x, {}).get("is_clickbait", False))
    )
    out["clickbait_reason"] = out["headline_id"].map(
        lambda x: combined_map.get(x, {}).get("clickbait_reason", "")
    )
    return out


def generate_daily_brief(client: Groq, model: str, df: pd.DataFrame) -> dict[str, Any]:
    sample_df = df.head(15)
    compact_records = sample_df[["headline_id", "category", "headline", "snippet"]].to_dict(
        orient="records"
    )

    system_prompt = (
        "You write neutral, strictly factual daily news briefs. "
        "CRITICAL RULES: "
        '"1) State ONLY facts explicitly present in the provided headlines and snippets. " '
        '"2) Never add outside facts, speculation, or opinion/loaded words. " '
        '"3) The combined text of all sentences must be AT MOST 200 words. " '
        '"4) For every sentence, list the exact `headline_id` values from the input that support it. " '
        '"Return ONLY valid JSON: " '
        '\'{"sentences": [{"text": "...", "headline_ids": ["ID1"]}]}\''
    )
    user_prompt = json.dumps({"items": compact_records}, ensure_ascii=False)

    data = _parse_json_payload(call_groq_json(client, model, system_prompt, user_prompt))
    sentences = data.get("sentences") if isinstance(data, dict) else None
    if not isinstance(sentences, list) or not sentences:
        raise ValueError("Model returned an empty or malformed brief.")

    valid_ids = set(df["headline_id"].tolist())
    verified_sentences = []
    unverified_ids_found = []

    for s in sentences:
        if not isinstance(s, dict):
            continue
        text = str(s.get("text", "")).strip()
        raw_ids = s.get("headline_ids", [])
        if not text:
            continue
        cited_ids = [str(i).strip() for i in raw_ids] if isinstance(raw_ids, list) else []
        matched = [cid for cid in cited_ids if cid in valid_ids]
        unmatched = [cid for cid in cited_ids if cid not in valid_ids]
        unverified_ids_found.extend(unmatched)
        verified_sentences.append(
            {
                "text": text,
                "headline_ids": matched,
                "invalid_ids": unmatched,
            }
        )

    if not verified_sentences:
        raise ValueError("No valid sentences found in daily brief output.")

    full_brief_text = " ".join(item["text"] for item in verified_sentences)
    words = full_brief_text.split()
    word_count = len(words)
    over_limit = word_count > 200
    if over_limit:
        full_brief_text = " ".join(words[:200])

    return {
        "sentences": verified_sentences,
        "brief_text": full_brief_text,
        "word_count": min(word_count, 200),
        "raw_word_count": word_count,
        "over_limit": over_limit,
        "unverified_ids": sorted(set(unverified_ids_found)),
    }


def main() -> None:
    st.set_page_config(page_title="News Headline Categorizer & Daily Brief", layout="wide")
    st.title("News Headline Categorizer & Daily Brief")
    st.caption("AI-57 • Powered by Streamlit, pandas, and Groq")

    api_key = get_groq_api_key()
    model_name = st.sidebar.text_input("Groq Model", value=DEFAULT_MODEL)
    if not api_key:
        st.sidebar.error("`GROQ_API_KEY` not found in `st.secrets` or environment variables.")
    else:
        st.sidebar.success("Groq API key detected.")

    uploaded_file = st.file_uploader("Upload `headlines.csv`", type=["csv"])
    if uploaded_file is None:
        st.info("Upload a CSV file with columns: `headline_id`, `published_at`, `source`, `headline`, `snippet`.")
        return

    df, status_msg = load_and_validate_csv(uploaded_file)
    if df is None:
        st.error(status_msg)
        return

    st.success(status_msg)
    with st.expander("Preview Cleaned Headlines", expanded=False):
        st.dataframe(df, use_container_width=True)

    if st.button("Categorize & Generate Brief", type="primary", disabled=not api_key):
        client = Groq(api_key=api_key)
        try:
            with st.spinner("Categorizing headlines and checking clickbait..."):
                categorized_df = categorize_headlines(client, model_name, df)
            with st.spinner("Generating grounded daily brief..."):
                brief_data = generate_daily_brief(client, model_name, categorized_df)

            st.session_state["categorized_df"] = categorized_df
            st.session_state["brief_data"] = brief_data
        except Exception as exc:
            st.error(f"Processing failed: {exc}")
            return

    if "categorized_df" not in st.session_state or "brief_data" not in st.session_state:
        return

    cat_df: pd.DataFrame = st.session_state["categorized_df"]
    brief_data: dict[str, Any] = st.session_state["brief_data"]

    counts_series = cat_df["category"].value_counts().reindex(CATEGORIES, fill_value=0)
    counts_df = counts_series.reset_index()
    counts_df.columns = ["Category", "Count"]

    col_left, col_right = st.columns([1.1, 1.3])

    with col_left:
        st.subheader("Category Counts")
        st.bar_chart(counts_df.set_index("Category"))
        st.dataframe(counts_df, use_container_width=True, hide_index=True)

    with col_right:
        st.subheader("Daily Brief Panel")
        if brief_data["over_limit"]:
            st.warning(
                f"Brief exceeded 200 words ({brief_data['raw_word_count']}) words and was truncated to 200 words."
            )
        if brief_data["unverified_ids"]:
            st.warning(
                f"Ignored unknown headline IDs returned by model: {', '.join(brief_data['unverified_ids'])}"
            )

        st.markdown(f"**{brief_data['brief_text']}**")
        st.caption(f"Word count: {brief_data['word_count']} / 200 words")

        with st.expander("Sentence Traceability (`headline_ids`)"):
            for idx, item in enumerate(brief_data["sentences"], start=1):
                ids_label = ", ".join(item["headline_ids"]) if item["headline_ids"] else "None verified"
                st.write(f"**{idx}.** {item['text']}")
                st.caption(f"Sources: `{ids_label}`")

    st.divider()
    st.subheader("Filtered Headlines & Clickbait Detection")

    filter_col1, filter_col2 = st.columns(2)
    with filter_col1:
        selected_categories = st.multiselect(
            "Filter by Category",
            options=CATEGORIES,
            default=CATEGORIES,
        )
    with filter_col2:
        clickbait_filter = st.selectbox(
            "Clickbait Filter",
            options=["All", "Clickbait Only", "Non-Clickbait Only"],
        )

    filtered = cat_df[cat_df["category"].isin(selected_categories)]
    if clickbait_filter == "Clickbait Only":
        filtered = filtered[filtered["is_clickbait"]]
    elif clickbait_filter == "Non-Clickbait Only":
        filtered = filtered[~filtered["is_clickbait"]]

    st.caption(f"Showing {len(filtered)} of {len(cat_df)} unique headlines")
    display_cols = ["headline_id", "category", "source", "headline", "is_clickbait", "clickbait_reason"]
    st.dataframe(filtered[display_cols], use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
