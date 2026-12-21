import { afterEach, describe, expect, it, vi } from 'vitest';

import { StringSegment, StringTranslation } from '.';
import { EditorAction, EditorState, reducer } from './reducer';
import { saveTranslation } from './segments';

const segment = {
    type: 'string',
    id: 1,
    contentPath: 'body.block',
    source: 'Venue Name',
    editUrl: '/edit/1/',
} as StringSegment;

const kept: StringTranslation = {
    value: 'Venue Name',
    isSaving: false,
    isErrored: false,
    comment: 'Translation not needed',
    translatedBy: null,
    outdatedKind: '',
    outdatedNote: '',
    sourceDiff: [],
    isOriginal: true,
};

// Runs a save against a mocked server and returns the state it leaves behind
const stateAfter = async (
    request: { value: string; keepOriginal?: boolean },
    before: Map<number, StringTranslation>,
    server: () => Promise<unknown>
) => {
    vi.stubGlobal('fetch', vi.fn(server));
    let state: EditorState = {
        stringTranslations: before,
        segmentOverrides: new Map(),
        editingSegments: new Set(),
    };
    saveTranslation({
        ...request,
        segment,
        twinIds: [1, 2],
        translation: before.get(1),
        csrfToken: 'token',
        dispatch: (action: EditorAction) => {
            state = reducer(state, action);
        },
    });
    await new Promise((resolve) => setTimeout(resolve));
    return state.stringTranslations;
};

describe('saveTranslation', () => {
    afterEach(() => vi.unstubAllGlobals());

    it('undoes a kept original on every segment sharing its row', async () => {
        const after = await stateAfter(
            { value: '' },
            new Map([
                [1, kept],
                [2, kept],
            ]),
            () => Promise.resolve({ status: 200 })
        );

        expect(after.size).toBe(0);
    });

    it('still shows the kept original when the undo gets no answer', async () => {
        const after = await stateAfter(
            { value: '' },
            new Map([
                [1, kept],
                [2, kept],
            ]),
            () => Promise.reject(new Error('offline'))
        );

        [1, 2].forEach((id) =>
            expect(after.get(id)).toMatchObject({
                value: 'Venue Name',
                isOriginal: true,
                isErrored: true,
                isSaving: false,
            })
        );
    });

    it('offers undo after a failed keep', async () => {
        const after = await stateAfter(
            { value: '', keepOriginal: true },
            new Map(),
            () => Promise.resolve({ status: 500 })
        );

        expect(after.get(1)).toMatchObject({
            value: 'Venue Name',
            isOriginal: true,
            isErrored: true,
        });
    });
});
