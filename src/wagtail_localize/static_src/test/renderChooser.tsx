import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';

// Renders an element into jsdom and waits for pending fetch promises to settle.
export const renderAndSettle = async (
    element: React.ReactElement
): Promise<HTMLElement> => {
    const container = document.createElement('div');
    document.body.appendChild(container);
    await act(async () => {
        ReactDOM.render(element, container);
    });
    await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 0));
    });
    return container;
};

export const mockFetchStatus = (status: number, body: unknown = {}) => {
    globalThis.fetch = (() =>
        Promise.resolve(
            new Response(JSON.stringify(body), { status })
        )) as typeof fetch;
};
