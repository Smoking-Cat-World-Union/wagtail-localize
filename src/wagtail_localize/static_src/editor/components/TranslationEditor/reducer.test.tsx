import { describe, expect, it } from 'vitest';

import { StringTranslationAPI } from '.';
import {
    EditorState,
    EDIT_STRING_TRANSLATION,
    TRANSLATION_DELETED,
    TRANSLATION_SAVE_SERVER_ERROR,
    TRANSLATION_SAVED,
    reducer,
} from './reducer';

const emptyState: EditorState = {
    stringTranslations: new Map(),
    segmentOverrides: new Map(),
    editingSegments: new Set(),
};

const savedTranslation = (
    translationType: StringTranslationAPI['translation_type'],
    data: string
): StringTranslationAPI => ({
    string_id: 1,
    segment_id: 7,
    data,
    error: '',
    comment: 'Saved',
    last_translated_by: null,
    outdated_kind: '',
    outdated_note: '',
    source_diff: [],
    translation_type: translationType,
});

describe('translation editor state for a kept original', () => {
    it('marks a saved original as kept', () => {
        const state = reducer(emptyState, {
            type: TRANSLATION_SAVED,
            segmentId: 7,
            translation: savedTranslation('original', 'Venue Name'),
        });

        expect(state.stringTranslations.get(7)?.isOriginal).toBe(true);
    });

    it('does not mark a saved manual translation as kept', () => {
        const state = reducer(emptyState, {
            type: TRANSLATION_SAVED,
            segmentId: 7,
            translation: savedTranslation('manual', 'Název místa'),
        });

        expect(state.stringTranslations.get(7)?.isOriginal).toBe(false);
    });

    it('marks a string as kept while the save is pending', () => {
        const saving = reducer(emptyState, {
            type: EDIT_STRING_TRANSLATION,
            segmentId: 7,
            value: 'Venue Name',
            isOriginal: true,
        });

        expect(saving.stringTranslations.get(7)?.isSaving).toBe(true);
        expect(saving.stringTranslations.get(7)?.isOriginal).toBe(true);
    });

    it('a pending value save is not a kept original', () => {
        const kept = reducer(emptyState, {
            type: TRANSLATION_SAVED,
            segmentId: 7,
            translation: savedTranslation('original', 'Venue Name'),
        });

        const saving = reducer(kept, {
            type: EDIT_STRING_TRANSLATION,
            segmentId: 7,
            value: 'Název místa',
            isOriginal: false,
        });

        expect(saving.stringTranslations.get(7)?.isOriginal).toBe(false);
    });

    it('a string that failed to be marked still shows Undo', () => {
        const pending = reducer(emptyState, {
            type: EDIT_STRING_TRANSLATION,
            segmentId: 7,
            value: 'Venue Name',
            isOriginal: true,
        });

        const failed = reducer(pending, {
            type: TRANSLATION_SAVE_SERVER_ERROR,
            segmentId: 7,
        });

        expect(failed.stringTranslations.get(7)?.isErrored).toBe(true);
        expect(failed.stringTranslations.get(7)?.isOriginal).toBe(true);
    });

    it('a failed value save is not a kept original', () => {
        const pending = reducer(emptyState, {
            type: EDIT_STRING_TRANSLATION,
            segmentId: 7,
            value: 'Název místa',
            isOriginal: false,
        });

        const failed = reducer(pending, {
            type: TRANSLATION_SAVE_SERVER_ERROR,
            segmentId: 7,
        });

        expect(failed.stringTranslations.get(7)?.isErrored).toBe(true);
        expect(failed.stringTranslations.get(7)?.isOriginal).toBe(false);
    });

    it('leaves the segment untranslated once the kept original is undone', () => {
        const kept = reducer(emptyState, {
            type: TRANSLATION_SAVED,
            segmentId: 7,
            translation: savedTranslation('original', 'Venue Name'),
        });

        const undone = reducer(kept, {
            type: TRANSLATION_DELETED,
            segmentId: 7,
        });

        expect(undone.stringTranslations.has(7)).toBe(false);
    });
});
