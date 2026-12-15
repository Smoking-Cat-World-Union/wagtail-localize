import React, { FunctionComponent } from 'react';
import gettext from 'gettext';

import { useChosenObject } from '../../hooks/useChosenObject';

interface DocumentAPI {
    id: number;
    title: string;
}

interface DocumentChooserProps {
    adminBaseUrl: string;
    documentId: number | null;
}

const DocumentChooser: FunctionComponent<DocumentChooserProps> = ({
    adminBaseUrl,
    documentId,
}) => {
    const { info: documentInfo, isMissing } = useChosenObject<DocumentAPI>(
        documentId
            ? `${adminBaseUrl}localize/api/documents/${documentId}/`
            : null
    );

    // Render
    let classNames = ['chooser', 'document-chooser'];
    let inner;
    if (documentId) {
        if (isMissing) {
            inner = <p>{gettext('Document not found')}</p>;
        } else if (documentInfo) {
            inner = (
                <div className="chosen">
                    <span className="title">{documentInfo.title}</span>

                    <ul className="actions" style={{ listStyleType: 'none' }}>
                        <li>
                            <a
                                href={`${adminBaseUrl}documents/edit/${documentInfo.id}/`}
                                className="edit-link button button-small button-secondary"
                                target="_blank"
                                rel="noopener noreferrer"
                            >
                                {gettext('Edit this document')}
                            </a>
                        </li>
                    </ul>
                </div>
            );
        } else {
            inner = <p>{gettext('Fetching document information...')}</p>;
        }
    } else {
        classNames.push('blank');

        inner = (
            <div className="unchosen">
                <button
                    type="button"
                    className="button action-choose button-small button-secondary"
                >
                    {gettext('Choose a document')}
                </button>
            </div>
        );
    }

    return <div className={classNames.join(' ')}>{inner}</div>;
};

export default DocumentChooser;
