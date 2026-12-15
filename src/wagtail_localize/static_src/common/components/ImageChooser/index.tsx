import React, { FunctionComponent } from 'react';
import gettext from 'gettext';

import { useChosenObject } from '../../hooks/useChosenObject';

interface ImageAPI {
    id: number;
    title: string;
    thumbnail: {
        url: string;
        width: number;
        height: number;
    };
}

interface ImageChooserProps {
    adminBaseUrl: string;
    imageId: number | null;
}

const ImageChooser: FunctionComponent<ImageChooserProps> = ({
    adminBaseUrl,
    imageId,
}) => {
    const { info: imageInfo, isMissing } = useChosenObject<ImageAPI>(
        imageId ? `${adminBaseUrl}localize/api/images/${imageId}/` : null
    );

    // Render
    let classNames = ['chooser', 'image-chooser'];
    let inner;
    if (imageId) {
        if (isMissing) {
            inner = <p>{gettext('Image not found')}</p>;
        } else if (imageInfo) {
            inner = (
                <div className="chosen">
                    <div className="preview-image">
                        <img
                            alt={imageInfo.title}
                            className="show-transparency"
                            src={imageInfo.thumbnail.url}
                            title={imageInfo.title}
                            width={imageInfo.thumbnail.width}
                            height={imageInfo.thumbnail.height}
                        />
                    </div>

                    <ul className="actions" style={{ listStyleType: 'none' }}>
                        <li>
                            <a
                                href={`${adminBaseUrl}images/${imageInfo.id}/`}
                                className="edit-link button button-small button-secondary"
                                target="_blank"
                                rel="noopener noreferrer"
                            >
                                {gettext('Edit this image')}
                            </a>
                        </li>
                    </ul>
                </div>
            );
        } else {
            inner = <p>{gettext('Fetching image information...')}</p>;
        }
    } else {
        classNames.push('blank');

        inner = (
            <div className="unchosen">
                <button
                    type="button"
                    className="button action-choose button-small button-secondary"
                >
                    {gettext('Choose an image')}
                </button>
            </div>
        );
    }

    return <div className={classNames.join(' ')}>{inner}</div>;
};

export default ImageChooser;
