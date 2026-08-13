from __future__ import annotations

from dataclasses import dataclass

MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "welcome": (
            "Welcome to <b>Job Intelligence</b>. Find, filter, save, and track relevant roles."
        ),
        "help": (
            "<b>Commands</b>\n\n"
            "/jobs or /latest: newest roles\n"
            "/search &lt;keyword&gt;: search\n"
            "/remote: remote roles\n"
            "/recommendations: personalized matches\n"
            "/saved: saved jobs\n"
            "/profile: preferences\n"
            "/alerts: job alerts\n"
            "/subscribe &lt;query&gt;: create an alert\n"
            "/unsubscribe: choose an alert to remove\n"
            "/delete_me: erase your profile, saves, and alerts"
        ),
        "no_results": "No matching jobs found. Try a broader keyword or another filter.",
        "search_prompt": "Send a search phrase, for example: <i>senior React remote</i>.",
        "profile_missing": "Your profile is not available. Send /start to create it.",
        "profile_deleted": "Your profile, saved jobs, and alerts were deleted.",
        "profile_delete_confirm": "Delete your profile, saved jobs, and alerts permanently?",
        "saved": "Saved jobs",
        "alerts": "Your alerts",
        "alert_created": "Alert <b>{name}</b> created for: {query}.",
        "alert_removed": "Alert removed.",
        "admin_forbidden": "This command is restricted.",
        "admin_stats": "<b>Admin statistics</b>\n\n{body}",
        "rate_limited": "Please slow down and try again in a moment.",
        "unknown_job": "That job is no longer available.",
        "saved_ok": "Job saved.",
        "unsaved_ok": "Job removed from saved jobs.",
        "updated": "Profile updated.",
        "profile_intro": (
            "<b>Your profile</b>\nRole: {role}\nExperience: {experience}\n"
            "Remote only: {remote}\nLocations: {locations}\nSkills: {skills}"
        ),
        "role_prompt": "What role or title are you targeting? Send /skip to leave it unspecified.",
        "experience_prompt": (
            "Experience level? Reply with internship, entry, junior, mid, senior, lead, or /skip."
        ),
        "remote_prompt": "Should recommendations be remote only? Reply yes or no.",
        "locations_prompt": "Preferred locations, comma-separated, or /skip.",
        "skills_prompt": "Preferred skills, comma-separated, or /skip.",
        "alert_prompt": "Send an alert query, for example: <i>React remote full-time</i>.",
    },
    "am": {
        "welcome": "እንኳን ወደ <b>Job Intelligence</b> በደህና መጡ።",
        "help": (
            "<b>ትእዛዞች</b>\n\n/jobs: አዳዲስ ስራዎች\n"
            "/search &lt;ቃል&gt;: ፈልግ\n/remote: የርቀት ስራዎች\n"
            "/saved: የተቀመጡ\n/profile: መገለጫ\n/alerts: ማሳወቂያዎች"
        ),
        "no_results": "የሚዛመድ ስራ አልተገኘም።",
        "search_prompt": "የፍለጋ ቃል ይላኩ።",
        "profile_missing": "መገለጫዎ አልተገኘም። /start ይላኩ።",
        "profile_deleted": "መገለጫዎ፣ የተቀመጡ ስራዎች እና ማሳወቂያዎች ተሰርዘዋል።",
        "profile_delete_confirm": "መገለጫዎን እና የተቀመጡ ውሂቦችን ለዘላለም ይሰርዙ?",
        "saved": "የተቀመጡ ስራዎች",
        "alerts": "የእርስዎ ማሳወቂያዎች",
        "alert_created": "ማሳወቂያው ተፈጥሯል።",
        "alert_removed": "ማሳወቂያው ተሰርዟል።",
        "admin_forbidden": "ይህ ትእዛዝ ለአስተዳዳሪ ብቻ ነው።",
        "admin_stats": "<b>የአስተዳዳሪ ስታቲስቲክስ</b>\n\n{body}",
        "rate_limited": "እባክዎ ትንሽ ይጠብቁ።",
        "unknown_job": "ይህ ስራ አይገኝም።",
        "saved_ok": "ስራው ተቀምጧል።",
        "unsaved_ok": "ስራው ከተቀመጡት ተወግዷል።",
        "updated": "መገለጫው ተሻሽሏል።",
        "profile_intro": (
            "<b>መገለጫ</b>\nሚና: {role}\nልምድ: {experience}\n"
            "የርቀት ብቻ: {remote}\nአካባቢ: {locations}\nክህሎቶች: {skills}"
        ),
        "role_prompt": "የሚፈልጉትን ሚና ይላኩ። /skip ይጫኑ።",
        "experience_prompt": "የልምድ ደረጃዎን ይላኩ።",
        "remote_prompt": "የርቀት ስራ ብቻ? yes ወይም no ይላኩ።",
        "locations_prompt": "የሚመርጧቸውን አካባቢዎች በኮማ ይላኩ።",
        "skills_prompt": "የሚመርጧቸውን ክህሎቶች በኮማ ይላኩ።",
        "alert_prompt": "የማሳወቂያ ፍለጋ ይላኩ።",
    },
}


@dataclass(frozen=True, slots=True)
class Translator:
    language_code: str = "en"

    @property
    def language(self) -> str:
        return "am" if self.language_code.casefold().startswith("am") else "en"

    def text(self, key: str, **values: object) -> str:
        template = MESSAGES[self.language].get(key, MESSAGES["en"].get(key, key))
        return template.format(**values)
