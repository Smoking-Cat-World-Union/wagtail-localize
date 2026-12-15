import React, { FunctionComponent } from 'react';
import gettext from 'gettext';

import { useChosenObject } from '../../hooks/useChosenObject';

interface PageAPI {
    id: number;
    title: string;
}

interface PageChooserProps {
    adminBaseUrl: string;
    pageId: number | null;
}

const PageChooser: FunctionComponent<PageChooserProps> = ({
    adminBaseUrl,
    pageId,
}) => {
    const { info: pageInfo, isMissing } = useChosenObject<PageAPI>(
        pageId ? `${adminBaseUrl}localize/api/pages/${pageId}/` : null
    );

    // Render
    let classNames = ['chooser', 'page-chooser'];
    let inner;
    if (pageId) {
        if (isMissing) {
            inner = <p>{gettext('Page not found')}</p>;
        } else if (pageInfo) {
            inner = (
                <div className="chosen">
                    <span className="title">{pageInfo.title}</span>

                    <ul className="actions" style={{ listStyleType: 'none' }}>
                        <li>
                            <a
                                href={`${adminBaseUrl}pages/${pageInfo.id}/edit/`}
                                className="edit-link button button-small button-secondary"
                                target="_blank"
                                rel="noopener noreferrer"
                            >
                                {gettext('Edit this page')}
                            </a>
                        </li>
                    </ul>
                </div>
            );
        } else {
            inner = <p>{gettext('Fetching page information...')}</p>;
        }
    } else {
        classNames.push('blank');

        inner = (
            <div className="unchosen">
                <button
                    type="button"
                    className="button action-choose button-small button-secondary"
                >
                    {gettext('Choose a page')}
                </button>
            </div>
        );
    }

    return <div className={classNames.join(' ')}>{inner}</div>;
};

export default PageChooser;
