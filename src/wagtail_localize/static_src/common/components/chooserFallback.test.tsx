import React from 'react';
import { describe, expect, it } from 'vitest';

import ImageChooser from './ImageChooser';
import DocumentChooser from './DocumentChooser';
import PageChooser from './PageChooser';
import SnippetChooser from './SnippetChooser';
import { mockFetchStatus, renderAndSettle } from '../../test/renderChooser';

const snippetModel = {
    app_label: 'app',
    model_name: 'thing',
    verbose_name: 'thing',
    verbose_name_plural: 'things',
};

describe('a chooser whose chosen object no longer exists', () => {
    it('shows a fallback for a missing image', async () => {
        mockFetchStatus(404, { detail: 'Not found.' });
        const container = await renderAndSettle(
            <ImageChooser adminBaseUrl="/admin/" imageId={5096} />
        );
        expect(container.textContent).toContain('Image not found');
        expect(container.querySelector('img')).toBeNull();
    });

    it('shows a fallback for a missing document', async () => {
        mockFetchStatus(404);
        const container = await renderAndSettle(
            <DocumentChooser adminBaseUrl="/admin/" documentId={7} />
        );
        expect(container.textContent).toContain('Document not found');
    });

    it('shows a fallback for a missing page', async () => {
        mockFetchStatus(404);
        const container = await renderAndSettle(
            <PageChooser adminBaseUrl="/admin/" pageId={7} />
        );
        expect(container.textContent).toContain('Page not found');
    });

    it('shows a fallback for a missing snippet', async () => {
        mockFetchStatus(404);
        const container = await renderAndSettle(
            <SnippetChooser
                adminBaseUrl="/admin/"
                snippetModel={snippetModel}
                snippetId={7}
            />
        );
        expect(container.textContent).toContain('thing not found');
    });
});

describe('a chooser whose chosen object exists', () => {
    it('still renders the image', async () => {
        mockFetchStatus(200, {
            id: 1,
            title: 'Cat',
            thumbnail: { url: '/cat.png', width: 10, height: 10 },
        });
        const container = await renderAndSettle(
            <ImageChooser adminBaseUrl="/admin/" imageId={1} />
        );
        expect(container.querySelector('img')?.getAttribute('src')).toBe(
            '/cat.png'
        );
    });
});
