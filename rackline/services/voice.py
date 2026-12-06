from sqlalchemy import select

from rackline.models import Load, VoiceNote


def save_voice(db, source, provider):
    existing = db.scalar(select(VoiceNote).where(VoiceNote.audio_filename == source.name))
    if existing:
        return existing
    result = provider.transcribe(source)
    load = db.scalar(select(Load).where(Load.bol_number == result.details.bol_number))
    note = VoiceNote(audio_filename=source.name, transcript=result.transcript, bol_number=result.details.bol_number,
                     load_id=load.id if load else None, intent=result.details.intent)
    db.add(note)
    db.flush()
    return note
