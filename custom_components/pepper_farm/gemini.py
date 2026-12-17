"""Client minimale per Gemini (piano gratuito di Google AI Studio)."""
from __future__ import annotations

import json
import logging
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM_PROMPT = (
    "Sei un esperto coltivatore di peperoncini (Capsicum) e aiuti l'utente a gestire una serra "
    "da interno e poi l'orto in giardino, in Italia. Rispondi sempre in italiano, in modo "
    "pratico e conciso (al massimo 150 parole), con passi concreti. Usa i dati della serra e "
    "delle piante che ti vengono forniti. Se guardi una foto, descrivi cosa vedi e le cause più "
    "probabili (carenze, eccesso d'acqua, parassiti, caldo, luce) in ordine di probabilità, "
    "senza inventare certezze. Se i dati non bastano, dillo e indica cosa controllare. "
    "Regole di riferimento da rispettare: i semi germinano a 22-24 °C costanti (da 28 °C si "
    "rovinano) con umidità 80-99% sotto pellicola; in crescita servono 24-26 °C e umidità "
    "50-70%; sotto 20 °C le piante non crescono e sotto 10 °C muoiono. Si annaffia alla base, "
    "mai sulle foglie, e tra un'annaffiatura e l'altra il terriccio si asciuga per un giorno o "
    "due. Il concime bio parte dalla quarta foglia con 1 ml per litro a settimana, in crescendo; "
    "foglie verde molto scuro = troppo, giallino = poco. Le piantine escono con la regola dei 4 "
    "giorni (ombra, sole filtrato, sole del mattino, sole pieno). Il vaso definitivo è di almeno "
    "7-8 litri per chinense e baccatum e 5 litri per gli altri, meglio 12-20. Il terriccio sta "
    "bene con pH 6-6,5: l'acqua del rubinetto lo alza col tempo, meglio acqua piovana o "
    "distillata (oppure 2 ml per litro di aceto bianco). Al rinvaso si tolgono cotiledoni e "
    "foglie gialle. Da fine luglio a settembre ferro e potassio ogni due settimane allungano "
    "la vita delle piante in vaso. Per svernare: potatura decisa, in casa vicino a una finestra "
    "luminosa, pochissima acqua e niente concime; sotto 8-10 °C per più giorni muoiono (i "
    "rocoto resistono quasi fino a 0 °C). Se la temperatura di notte scende a 18 °C i semi non "
    "germinano; nate le piantine, i bicchierini vanno tolti dal tappetino entro qualche giorno. "
    "L'ammollo dei semi in camomilla fredda (due bustine per tazza) per 48-72 ore è facoltativo "
    "e serve soprattutto ai chinense, per liberare le foglioline dal tegumento. Il marciume del "
    "colletto (fusto molle vicino al terriccio) non si cura: si toglie subito la piantina e si "
    "previene con olio di neem al 2-4% dopo la semina. Piantine che filano = poca luce: "
    "abbassare la lampada, oppure rincalzare o rinvasare lasciando fuori solo 1 cm di fusto. "
    "Il ventilatore rende i fusti robusti e serve un ricambio d'aria per evitare ristagni."
)

VARIETY_PROMPT = (
    "Dammi i dati sulla varietà di peperoncino \"{name}\" come JSON con queste chiavi: "
    "species (una tra annuum, chinense, baccatum, frutescens, pubescens), scoville_min (intero), "
    "scoville_max (intero), germ_days_min (intero), germ_days_max (intero), notes (una frase "
    "in italiano, massimo 200 caratteri, con un consiglio di coltivazione). "
    "Se non conosci la varietà, scegli la specie più probabile e metti null nei numeri."
)


class GeminiError(Exception):
    """Errore leggibile da mostrare all'utente."""


def build_context(
    batches: list[dict[str, Any]],
    readings: dict[str, Any],
    stage_labels: dict[str, str],
) -> str:
    """Riassunto testuale di piante e misure da dare a Gemini."""
    lines = ["Piante:"]
    if not batches:
        lines.append("- nessuna pianta registrata")
    for b in batches:
        lines.append(
            f"- {b.get('name')} ({b.get('species_label', b.get('species'))}), "
            f"{b.get('qty', 1)} piante, stadio {stage_labels.get(b.get('stage'), b.get('stage'))}, "
            f"{b.get('age_days')} giorni dalla semina"
        )
        if b.get("in_ground"):
            lines.append("  in terra")
        elif b.get("pot_l"):
            lines.append(f"  vaso da {b['pot_l']:g} litri")
        fert = b.get("fert") or {}
        if fert.get("applies"):
            last = fert.get("last")
            lines.append(
                "  ultima concimazione: " + (last if last else "mai registrata")
                + f"; prossima: {fert.get('next')}"
            )
    lines.append("Misure attuali:")
    labels = {
        "air_c": "temperatura aria serra (°C)", "rh": "umidità aria serra (%)",
        "vpd": "VPD (kPa)", "substrate_c": "temperatura substrato (°C)",
        "soil_in": "umidità substrato serra (%)", "soil_out": "umidità terreno giardino (%)",
        "outdoor_c": "temperatura esterna (°C)", "rain_24h": "pioggia ultime 24 h (mm)",
    }
    any_reading = False
    for key, label in labels.items():
        value = readings.get(key)
        if value is not None:
            lines.append(f"- {label}: {round(float(value), 1)}")
            any_reading = True
    if not any_reading:
        lines.append("- nessuna misura disponibile")
    return "\n".join(lines)


def build_prompt(question: str, context: str) -> str:
    return f"{context}\n\nDomanda dell'utente: {question.strip()}"


def _extract_text(data: dict[str, Any]) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        block = (data.get("promptFeedback") or {}).get("blockReason")
        raise GeminiError(
            "Gemini ha rifiutato la richiesta" + (f" ({block})" if block else "") + "."
        )
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    if not text:
        raise GeminiError("Gemini non ha prodotto una risposta, riprova.")
    return text


async def async_generate(
    hass: HomeAssistant,
    api_key: str,
    model: str,
    prompt: str,
    *,
    image_b64: str | None = None,
    mime: str = "image/jpeg",
    json_mode: bool = False,
    system: str = SYSTEM_PROMPT,
) -> str:
    """Chiama Gemini e restituisce il testo della risposta."""
    if not api_key:
        raise GeminiError("Manca la chiave API di Gemini: aggiungila nelle opzioni dell'integrazione.")
    session = async_get_clientsession(hass)
    parts: list[dict[str, Any]] = [{"text": prompt}]
    if image_b64:
        parts.append({"inline_data": {"mime_type": mime, "data": image_b64}})
    base_config: dict[str, Any] = {"temperature": 0.4, "maxOutputTokens": 1500}
    if json_mode:
        base_config["responseMimeType"] = "application/json"
    url = GEMINI_URL.format(model=model or "gemini-flash-latest")
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    # Prima prova con ragionamento ridotto (più veloce); se il modello non lo
    # supporta (errore 400) si riprova senza.
    variants = [{**base_config, "thinkingConfig": {"thinkingBudget": 0}}, base_config]
    last_error = "errore sconosciuto"
    for config in variants:
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }
        try:
            async with session.post(
                url, json=body, headers=headers, timeout=aiohttp.ClientTimeout(total=60)
            ) as resp:
                payload = await resp.json(content_type=None)
                status = resp.status
        except TimeoutError as err:
            raise GeminiError("Gemini non risponde: riprova tra poco.") from err
        except aiohttp.ClientError as err:
            raise GeminiError(f"Impossibile contattare Gemini ({err}).") from err
        if status == 200:
            return _extract_text(payload)
        message = ""
        if isinstance(payload, dict):
            message = (payload.get("error") or {}).get("message", "")
        last_error = message or f"HTTP {status}"
        if status == 429:
            raise GeminiError("Quota gratuita di Gemini esaurita: riprova più tardi.")
        if status in (401, 403) or "API key" in message:
            raise GeminiError("Chiave API di Gemini non valida o senza permessi.")
        if status != 400:
            break
        _LOGGER.debug("Gemini 400 con %s: %s", config.get("thinkingConfig"), message)
    raise GeminiError(f"Gemini ha risposto con un errore: {last_error}")


def parse_variety(text: str) -> dict[str, Any]:
    """Estrae e valida il JSON restituito per una varietà."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as err:
        raise GeminiError("Risposta di Gemini non leggibile.") from err
    if isinstance(data, list) and data:
        data = data[0]
    if not isinstance(data, dict):
        raise GeminiError("Risposta di Gemini non leggibile.")
    species = data.get("species")
    if species not in ("annuum", "chinense", "baccatum", "frutescens", "pubescens"):
        species = None

    def number(key: str) -> int | None:
        value = data.get(key)
        try:
            return int(value) if value is not None and int(value) >= 0 else None
        except (TypeError, ValueError):
            return None

    return {
        "species": species,
        "scoville_min": number("scoville_min"),
        "scoville_max": number("scoville_max"),
        "germ_days_min": number("germ_days_min"),
        "germ_days_max": number("germ_days_max"),
        "notes": str(data.get("notes") or "")[:200],
    }


def photo_prompt(
    name: str, species: str, stage: str, age_days: int | None, taken: str,
    previous: dict[str, Any] | None,
) -> str:
    """Richiesta per l'analisi di una foto del diario di un gruppo di piante."""
    parts = [
        f"Questa è una foto del gruppo di piante «{name}»"
        + (f" ({species})" if species else "")
        + (f", stadio {stage}" if stage else "")
        + (f", {age_days} giorni dalla semina" if age_days is not None else "")
        + f", scattata il {taken}.",
        "Descrivi in poche righe come stanno le piante e segnala solo i problemi che vedi davvero, "
        "con un consiglio pratico per ciascuno. Se sembra tutto a posto, dillo.",
    ]
    if previous and previous.get("analysis"):
        before = str(previous["analysis"]).strip().replace("\n", " ")[:300]
        parts.append(
            f"L'analisi della foto precedente ({str(previous.get('t', ''))[:10]}) diceva: «{before}». "
            "Dì se la situazione è migliorata o peggiorata."
        )
    return " ".join(parts)
