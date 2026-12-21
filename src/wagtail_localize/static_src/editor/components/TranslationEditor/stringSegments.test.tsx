import { describe, expect, it } from 'vitest';

import { Segment, StringSegment, StringTranslation } from '.';
import {
    hasOutdatedTextTranslation,
    twinIdsByStringSegment,
    untranslatedStringSegments,
} from './stringSegments';

const stringSegment = (
    id: number,
    contentPath: string,
    source: string
): StringSegment => ({
    type: 'string',
    id,
    contentPath,
    source,
    earlierTranslation: null,
    editUrl: `/edit/${id}/`,
    location: {
        tab: 'content',
        field: 'body',
        blockId: null,
        subFieldPath: [],
        helpText: '',
        widget: { type: 'text' },
    },
});

const translation = (
    outdatedKind: StringTranslation['outdatedKind'] = ''
): StringTranslation => ({
    value: 'Překlad',
    isSaving: false,
    isErrored: false,
    comment: '',
    translatedBy: null,
    outdatedKind,
    outdatedNote: '',
    sourceDiff: [],
    isOriginal: false,
});

describe('twinIdsByStringSegment', () => {
    it('groups segments of one context with the same source', () => {
        const segments: Segment[] = [
            stringSegment(1, 'body.a', 'Same sentence.'),
            stringSegment(2, 'body.a', 'Same sentence.'),
            stringSegment(3, 'body.a', 'Other sentence.'),
        ];

        const twins = twinIdsByStringSegment(segments);

        expect(twins.get(1)).toEqual([1, 2]);
        expect(twins.get(2)).toEqual([1, 2]);
        expect(twins.get(3)).toEqual([3]);
    });

    it('does not group the same source in another context', () => {
        const segments: Segment[] = [
            stringSegment(1, 'body.a', 'Same sentence.'),
            stringSegment(2, 'body.b', 'Same sentence.'),
        ];

        const twins = twinIdsByStringSegment(segments);

        expect(twins.get(1)).toEqual([1]);
        expect(twins.get(2)).toEqual([2]);
    });

    it('ignores the segments that are not strings', () => {
        const segments: Segment[] = [
            {
                type: 'related_object',
                id: 1,
                contentPath: 'body.a',
                source: null,
                dest: null,
                translationProgress: null,
                location: {
                    tab: 'content',
                    field: 'body',
                    blockId: null,
                    subFieldPath: [],
                    helpText: '',
                    widget: { type: 'text' },
                },
            },
            stringSegment(1, 'body.a', 'Sentence.'),
        ];

        const twins = twinIdsByStringSegment(segments);

        // The related object shares the id 1, but only the string segment is keyed
        expect(twins.get(1)).toEqual([1]);
        expect(twins.size).toBe(1);
    });
});

describe('untranslatedStringSegments', () => {
    it('counts only the string segments without a translation row', () => {
        const segments: Segment[] = [
            stringSegment(1, 'body.a', 'Done.'),
            stringSegment(2, 'body.a', 'Missing.'),
            {
                ...stringSegment(3, 'body.b', ''),
                type: 'synchronised_value',
            } as any,
        ];

        const missing = untranslatedStringSegments(
            segments,
            new Map([[1, translation()]])
        );

        expect(missing.map((segment) => segment.id)).toEqual([2]);
    });
});

describe('hasOutdatedTextTranslation', () => {
    it('is true for a text change only', () => {
        const segments: Segment[] = [stringSegment(1, 'body.a', 'Changed.')];

        expect(
            hasOutdatedTextTranslation(
                segments,
                new Map([[1, translation('text')]])
            )
        ).toBe(true);
        expect(
            hasOutdatedTextTranslation(
                segments,
                new Map([[1, translation('formatting')]])
            )
        ).toBe(false);
    });
});
