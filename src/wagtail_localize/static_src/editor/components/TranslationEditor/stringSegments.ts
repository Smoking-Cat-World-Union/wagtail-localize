import { Segment, StringSegment, StringTranslation } from '.';

// A sentence repeated in one field is one string in one context, so its segments
// share one translation row. Returns the ids of those segments (itself included) by
// segment id, so a save, a delete or an error can be applied to each of them.
export function twinIdsByStringSegment(
    segments: Segment[]
): Map<number, number[]> {
    const idsByTwin = new Map<string, number[]>();
    segments.forEach((segment) => {
        if (segment.type !== 'string') {
            return;
        }
        const twinKey = JSON.stringify([segment.contentPath, segment.source]);
        const ids = idsByTwin.get(twinKey) || [];
        ids.push(segment.id);
        idsByTwin.set(twinKey, ids);
    });

    const twinIds = new Map<number, number[]>();
    idsByTwin.forEach((ids) => {
        ids.forEach((id) => twinIds.set(id, ids));
    });
    return twinIds;
}

export function untranslatedStringSegments(
    segments: Segment[],
    stringTranslations: Map<number, StringTranslation>
): StringSegment[] {
    return segments.filter(
        (segment): segment is StringSegment =>
            segment.type === 'string' && !stringTranslations.has(segment.id)
    );
}

// Machine translation retranslates the untranslated strings and those whose source text changed
export function hasOutdatedTextTranslation(
    segments: Segment[],
    stringTranslations: Map<number, StringTranslation>
): boolean {
    return segments.some(
        (segment) =>
            segment.type === 'string' &&
            stringTranslations.get(segment.id)?.outdatedKind === 'text'
    );
}
