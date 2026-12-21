import React, { FunctionComponent } from 'react';
import styled from 'styled-components';
import gettext from 'gettext';

import Icon from '../../../common/components/Icon';
import Avatar from '../../../common/components/Avatar';

import PageChooser from '../../../common/components/PageChooser';
import ImageChooser from '../../../common/components/ImageChooser';
import DocumentChooser from '../../../common/components/DocumentChooser';
import SnippetChooser from '../../../common/components/SnippetChooser';

import {
    EditorProps,
    StringSegment,
    SynchronisedValueSegment,
    Segment,
    StringTranslation,
    StringTranslationAPI,
    SourceDiffPiece,
    SegmentOverride,
    SegmentOverrideAPI,
    Locale,
    RelatedObjectSegment,
} from '.';
import {
    EditorState,
    EditorAction,
    EDIT_STRING_TRANSLATION,
    TRANSLATION_SAVE_SERVER_ERROR,
    TRANSLATION_SAVED,
    TRANSLATION_DELETED,
    EDIT_OVERRIDE,
    OVERRIDE_SAVED,
    OVERRIDE_SAVE_SERVER_ERROR,
    DELETE_OVERRIDE,
    OVERRIDE_DELETED,
} from './reducer';

interface SaveTranslationRequest {
    segment: StringSegment;
    // The segments sharing this row, see `twinIdsByStringSegment`
    twinIds: number[];
    translation?: StringTranslation;
    // The text to store; an empty value deletes the row
    value: string;
    // Keeps the source text as the translation instead of storing `value`
    keepOriginal?: boolean;
    csrfToken: string;
    dispatch: React.Dispatch<EditorAction>;
}

// What the row shows while the save runs, and after a failed one
function pendingRow({
    segment,
    translation,
    value,
    keepOriginal,
}: SaveTranslationRequest) {
    if (keepOriginal) {
        // Keeping the original shows the source text until the server confirms it
        return { value: segment.source, isOriginal: true };
    }
    if (value) {
        return { value, isOriginal: false };
    }
    // A delete keeps the row as it was until the server confirms it, so a failed one
    // still shows the translation that is there
    return {
        value: translation ? translation.value : '',
        isOriginal: translation ? translation.isOriginal : false,
    };
}

export function saveTranslation(request: SaveTranslationRequest) {
    const { segment, twinIds, value, keepOriginal, csrfToken, dispatch } =
        request;
    const pending = pendingRow(request);
    const dispatchToTwins = (action: (segmentId: number) => EditorAction) => {
        twinIds.forEach((segmentId) => dispatch(action(segmentId)));
    };
    const serverError = (segmentId: number): EditorAction => ({
        type: TRANSLATION_SAVE_SERVER_ERROR,
        segmentId,
    });

    dispatchToTwins((segmentId) => ({
        type: EDIT_STRING_TRANSLATION,
        segmentId,
        value: pending.value,
        isOriginal: pending.isOriginal,
    }));
    if (value || keepOriginal) {
        // Create/update the translation
        const formData = new FormData();
        if (keepOriginal) {
            formData.append('keep_original', 'true');
        } else {
            formData.append('value', value);
        }

        fetch(segment.editUrl, {
            credentials: 'same-origin',
            method: 'PUT',
            body: formData,
            headers: {
                'X-CSRFToken': csrfToken,
            },
        })
            .then((response) => {
                if (response.status == 200 || response.status == 201) {
                    return response.json();
                } else {
                    throw new Error('Unrecognised HTTP status returned');
                }
            })
            .then((translation: StringTranslationAPI) => {
                dispatchToTwins((segmentId) => ({
                    type: TRANSLATION_SAVED,
                    segmentId,
                    translation,
                }));
            })
            .catch(() => dispatchToTwins(serverError));
    } else {
        // Delete the translation
        fetch(segment.editUrl, {
            credentials: 'same-origin',
            method: 'DELETE',
            headers: {
                'X-CSRFToken': csrfToken,
            },
        })
            .then((response) => {
                if (response.status == 200 || response.status == 404) {
                    dispatchToTwins((segmentId) => ({
                        type: TRANSLATION_DELETED,
                        segmentId,
                    }));
                } else {
                    dispatchToTwins(serverError);
                }
            })
            .catch(() => dispatchToTwins(serverError));
    }
}

function saveOverride(
    segment: SynchronisedValueSegment,
    value: any,
    csrfToken: string,
    dispatch: React.Dispatch<EditorAction>
) {
    dispatch({
        type: EDIT_OVERRIDE,
        segmentId: segment.id,
        value: value,
    });

    // Create/update the translation
    const formData = new FormData();
    formData.append('value', value);

    fetch(segment.editUrl, {
        credentials: 'same-origin',
        method: 'PUT',
        body: formData,
        headers: {
            'X-CSRFToken': csrfToken,
        },
    })
        .then((response) => {
            if (response.status == 200 || response.status == 201) {
                return response.json();
            } else {
                throw new Error('Unrecognised HTTP status returned');
            }
        })
        .then((override: SegmentOverrideAPI) => {
            dispatch({
                type: OVERRIDE_SAVED,
                segmentId: segment.id,
                override,
            });
        })
        .catch(() => {
            dispatch({
                type: OVERRIDE_SAVE_SERVER_ERROR,
                segmentId: segment.id,
            });
        });
}

function deleteOverride(
    segment: SynchronisedValueSegment,
    csrfToken: string,
    dispatch: React.Dispatch<EditorAction>
) {
    dispatch({
        type: DELETE_OVERRIDE,
        segmentId: segment.id,
    });

    // Delete the override
    fetch(segment.editUrl, {
        credentials: 'same-origin',
        method: 'DELETE',
        headers: {
            'X-CSRFToken': csrfToken,
        },
    }).then((response) => {
        if (response.status == 200 || response.status == 404) {
            dispatch({
                type: OVERRIDE_DELETED,
                segmentId: segment.id,
            });
        } else {
            dispatch({
                type: OVERRIDE_SAVE_SERVER_ERROR,
                segmentId: segment.id,
            });
        }
    });
}

interface SingleLineTextAreaProps {
    value: string;
    onChange?(newValue: string): void;
    onHitEnter?(): void;
    focusOnMount?: boolean;
}

// String, synchronised value and related object segments come from separate
// tables, so their ids overlap. This identifies a segment across all types.
export const segmentKey = (segment: Segment): string =>
    `${segment.type}-${segment.id}`;

const StyledTextArea = styled.textarea`
    border: none;
    border-radius: 0.3125rem;
    resize: none;
    white-space: normal;
`;

const SingleLineTextArea: FunctionComponent<SingleLineTextAreaProps> = ({
    value,
    onChange,
    onHitEnter,
    focusOnMount,
}) => {
    // Using a single line text area to get the wrapping behaviour we want. But it also allows the Grammarly plugin to work

    const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
        if (e.key == 'Enter' && onHitEnter) {
            e.preventDefault();
            onHitEnter();
        }
    };

    const onChangeValue = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
        if (onChange) {
            // Since we only want the wrapping behaviour and not newlines, we need to strip them out
            onChange(e.target.value.replace(/(\r\n|\n|\r)/gm, ''));
        }
    };

    // Resize the textarea whenever the value is changed
    const textAreaElement = React.useRef<HTMLTextAreaElement>(null);
    React.useEffect(() => {
        if (textAreaElement.current) {
            textAreaElement.current.style.height = '';
            textAreaElement.current.style.height =
                textAreaElement.current.scrollHeight + 'px';
        }
    }, [value, textAreaElement]);

    // Focus the textarea when it is mounted
    React.useEffect(() => {
        if (focusOnMount && textAreaElement.current) {
            textAreaElement.current.focus();
        }
    }, [textAreaElement]);

    return (
        <StyledTextArea
            rows={1}
            ref={textAreaElement}
            onChange={onChangeValue}
            onKeyDown={onKeyDown}
            value={value}
        />
    );
};

export const BlockLabel = styled.h3`
    border: 1px solid
        var(--w-color-border-furniture, var(--w-color-secondary-100));
    border-bottom: none;
    color: var(
        --w-color-surface-alert-information,
        var(--w-color-secondary-100)
    );
    padding-left: 11px;
    padding-right: 11px;
    padding-top: 7px;
    padding-bottom: 9px;
    display: inline-block;
    margin-bottom: 0;
    font-weight: bold;
`;

const BlockSegments = styled.ul`
    list-style-type: none;
    border: 1px solid var(--w-color-border-furniture, var(--w-color-grey-100));
    background-color: var(--w-color-surface-header, var(--w-color-grey-50));
    padding: 0;
    margin: 0;

    > li {
        &.errored {
            background-color: var(--w-color-critical-50, #fee7e8);
            color: var(--w-color-text-error, var(--w-color-grey-600));
            // !important required to override the border-bottom rule just below
            border: 1px solid var(--w-color-critical-100) !important;
            border-left-width: 5px !important;
        }

        &.incomplete {
            // !important required to override the border-bottom rule just below
            border-left: 5px solid var(--w-color-warning-100) !important;
        }

        &.outdated {
            // !important required to override the border-bottom rule just below
            border-left: 5px solid var(--w-color-warning-100) !important;

            svg.icon-warning {
                color: var(--w-color-warning-100);
            }
        }

        &.complete {
            // !important required to override the border-bottom rule just below
            border-left: 5px solid var(--w-color-positive-100) !important;
        }

        &:not(:last-child) {
            border-bottom: 1px solid var(--w-color-border-furniture, #eeeeee);
        }

        &:after {
            content: '';
            display: table;
            clear: both;
        }
    }
`;

const SegmentFieldLabel = styled.h4`
    margin: 0;
    padding: 15px 20px;
    background-color: var(
        --w-color-surface-panel-information,
        var(--w-color-secondary-50)
    );
    color: var(--w-text-surface-panel-information, var(--w-color-secondary));
    font-style: normal;
    font-weight: bold;
    padding-left: 20px;
`;

// Flex rows centre the separators on the labels and only the last label is bold,
// like the admin breadcrumbs
const SegmentFieldPathLabel = styled(SegmentFieldLabel)`
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    font-weight: normal;
`;

// Keeps each label together with the separator in front of it. A label moves to the
// next row whole, and only wraps inside itself when it is wider than the whole row
const SegmentFieldPathItem = styled.span`
    display: inline-flex;
    align-items: center;
    min-width: 0;
    overflow-wrap: anywhere;

    &:last-child {
        font-weight: bold;
    }
`;

const SegmentFieldPathSeparator = styled.span`
    display: inline-flex;
    margin: 0 0.5rem;

    .icon {
        width: 1rem;
        height: 1rem;
    }
`;

interface SegmentFieldPathProps {
    labels: string[];
}

const SegmentFieldPath: FunctionComponent<SegmentFieldPathProps> = ({
    labels,
}) => {
    if (labels.length === 0) {
        return null;
    }

    return (
        <SegmentFieldPathLabel>
            {labels.map((label, index) => (
                <SegmentFieldPathItem key={index}>
                    {index > 0 && (
                        <SegmentFieldPathSeparator>
                            <Icon name="arrow-right" />
                        </SegmentFieldPathSeparator>
                    )}
                    {label}
                </SegmentFieldPathItem>
            ))}
        </SegmentFieldPathLabel>
    );
};

const SegmentSource = styled.p`
    padding: 15px 20px;
    font-style: italic;

    &.title {
        font-size: 1.875rem;
        font-weight: 800;
        line-height: 1.3;
    }

    // Fixed admin palette pairs, not theme tokens: dark text on a pale
    // background keeps its contrast in both the light and the dark theme
    ins {
        color: var(--w-color-grey-600);
        background-color: var(--w-color-positive-50);
        text-decoration: none;
    }

    del {
        color: var(--w-color-grey-600);
        background-color: var(--w-color-critical-50);
        text-decoration: line-through;
        text-decoration-color: var(--w-color-critical-200);
        text-decoration-thickness: 2px;
        // Copying the source must skip the words that are no longer in it
        user-select: none;
    }
`;

// The current source sentence with what changed since the translation was
// written. Pieces are raw text, inline tags included, never injected as HTML.
const SourceDiff: FunctionComponent<{ pieces: SourceDiffPiece[] }> = ({
    pieces,
}) => (
    <>
        {pieces.map(([kind, text], index) => {
            if (kind === 'added') {
                return <ins key={index}>{text}</ins>;
            }
            if (kind === 'removed') {
                return <del key={index}>{text}</del>;
            }
            return <React.Fragment key={index}>{text}</React.Fragment>;
        })}
    </>
);

// The earlier translation of a split paragraph: a hint to start from, set apart from
// the source and the translation, and never mistaken for either
const EarlierTranslation = styled.div`
    margin-top: 0.5em;
    padding: 0.4em 0.8em;
    border-left: 3px solid
        var(--w-color-border-furniture, var(--w-color-grey-100));
    color: var(--w-color-text-label, var(--w-color-grey-600));
    font-size: 0.9em;
    line-height: 1.5em;
`;

const EarlierTranslationLabel = styled.span`
    display: block;
    font-size: 0.8em;
    font-weight: bold;
`;

const SegmentValue = styled.div`
    padding: 0.9em 1.2em;

    > p,
    > ${StyledTextArea} {
        font-size: 1.2em;
        font-style: italic;
        line-height: 1.5em;
        font-style: italic;
        font-weight: 600;
    }
`;

const ActionButton = styled.button`
    font-size: 0.8em;
    font-weight: bold;
    color: var(--w-color-text-button, var(--w-color-secondary));
    background-color: var(
        --w-color-surface-button-default,
        var(--w-color-secondary-50)
    );
    border: 1px solid
        var(--w-color-surface-button-default, var(--w-color-secondary-100));
    border-radius: 2px;
    padding: 5px 10px;

    &:hover {
        background-color: var(
            --w-color-surface-button-hover,
            var(--w-color-secondary-75)
        );
    }
`;

// Warning icon, note and button as one group, spaced by the gap alone
// Two groups: the outdated note, then who translated it and when. The outer
// flex wraps whole groups first; a group wraps inside only once it alone is
// wider than the row
const CommentGroups = styled.span`
    display: inline-flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    align-items: center;
    gap: 0.25rem 2rem;
    max-width: 100%;
`;

const CommentGroup = styled.span`
    display: inline-flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    align-items: center;
    gap: 0.25rem 0.5rem;
    max-width: 100%;

    // The gap spaces the items: drop the icon margin and Wagtail's
    // \`.avatar.small\` inline margin
    && .icon,
    && .avatar {
        margin: 0;
    }
`;

const SegmentToolbar = styled.ul`
    box-sizing: border-box;
    width: 100%;
    text-align: right;
    padding: 10px;
    margin: 0;

    > li {
        display: inline-block;

        &:not(:first-child) {
            margin-left: 15px;
        }
    }

    .icon {
        width: 1.3em;
        height: 1.3em;
        vertical-align: text-bottom;
        margin-left: 10px;

        &--green {
            color: #15704d;
        }

        &--red {
            color: #cd3239;
        }
    }
`;

const SegmentList = styled.ul`
    list-style-type: none;
    max-width: 1200px;
    padding-left: 0;
`;

interface EditorStringSegmentProps {
    segment: StringSegment;
    twinIds: number[];
    translation?: StringTranslation;
    isLocked: boolean;
    isEditing: boolean;
    setIsEditing(editing: boolean): void;
    dispatch: React.Dispatch<EditorAction>;
    csrfToken: string;
}

const EditorStringSegment: FunctionComponent<EditorStringSegmentProps> = ({
    segment,
    twinIds,
    translation,
    isLocked,
    isEditing,
    setIsEditing,
    dispatch,
    csrfToken,
}) => {
    const [editingValue, setEditingValue] = React.useState(
        (translation && translation.value) || ''
    );

    // The toolbar holds two groups: the outdated note, then who translated
    // it and when (`comment`) followed by the buttons
    let note = <></>;
    let comment = <></>;
    let buttons: React.ReactElement[] = [];
    let value: React.ReactFragment = <></>;
    const isOutdated = !!translation && !!translation.outdatedKind;
    // The hint lives only while the string has no translation and is not being edited
    const showEarlier =
        !translation && !isEditing && !!segment.earlierTranslation;
    const save = (
        change: Pick<SaveTranslationRequest, 'value' | 'keepOriginal'>
    ) =>
        saveTranslation({
            segment,
            twinIds,
            translation,
            csrfToken,
            dispatch,
            ...change,
        });

    if (isEditing && !isLocked) {
        const onClickSave = () => {
            setIsEditing(false);
            save({ value: editingValue });
        };

        const onClickCancel = () => {
            setIsEditing(false);
        };

        buttons = [
            <ActionButton key="cancel" onClick={onClickCancel}>
                {gettext('Cancel')}
            </ActionButton>,
            <ActionButton key="save" onClick={onClickSave}>
                {gettext('Save')}
            </ActionButton>,
        ];

        value = (
            <SingleLineTextArea
                onChange={setEditingValue}
                onHitEnter={onClickSave}
                value={editingValue}
                focusOnMount={true}
            />
        );
    } else if (translation && translation.isSaving) {
        comment = (
            <>
                {gettext('Saving...')} <Icon name="spinner" />
            </>
        );
        value = <p>{translation && translation.value}</p>;
    } else {
        // Saving the unchanged value is the confirmation: every save clears
        // the outdated mark on the server
        const onClickKeep = () => {
            if (translation) {
                save({ value: translation.value });
            }
        };

        const onClickEdit = () => {
            setIsEditing(true);
            setEditingValue((translation && translation.value) || '');
        };

        const onClickKeepOriginal = () => {
            save({ value: '', keepOriginal: true });
        };

        // Deleting the kept original leaves the string untranslated again
        const onClickUndo = () => {
            save({ value: '' });
        };

        // Opens the editor on the earlier translation, to be changed before it is saved
        const onClickStart = () => {
            setIsEditing(true);
            setEditingValue(segment.earlierTranslation || '');
        };

        if (translation && (translation.comment || translation.outdatedNote)) {
            // The note leads, before the translator's avatar: it is about the
            // source, while the avatar and comment say who translated it and when
            const showNote = translation.outdatedNote && !translation.isErrored;
            const translatedBy = translation.translatedBy;
            if (showNote) {
                note = (
                    <CommentGroup>
                        <Icon name="warning" />
                        <strong>{translation.outdatedNote}.</strong>
                        {isLocked ? null : (
                            <ActionButton onClick={onClickKeep}>
                                {gettext('Accept without edits')}
                            </ActionButton>
                        )}
                    </CommentGroup>
                );
            }
            comment = (
                <>
                    {translatedBy && translatedBy.avatar_url ? (
                        <Avatar
                            username={translatedBy.full_name}
                            avatarUrl={translatedBy.avatar_url}
                        />
                    ) : null}
                    <span>{translation.comment}</span>
                    {translation.isErrored ? (
                        <Icon name="warning" className="icon--red" />
                    ) : isOutdated ? null : (
                        <Icon name="check" className="icon--green" />
                    )}
                </>
            );
        }

        if (!isLocked) {
            const isKeptOriginal = !!translation && translation.isOriginal;

            if (showEarlier) {
                buttons.push(
                    <ActionButton key="start" onClick={onClickStart}>
                        {gettext('Start from this translation')}
                    </ActionButton>
                );
            }
            if (!translation) {
                buttons.push(
                    <ActionButton key="keep" onClick={onClickKeepOriginal}>
                        {gettext('Translation not needed')}
                    </ActionButton>
                );
            }
            if (isKeptOriginal) {
                buttons.push(
                    <ActionButton key="undo" onClick={onClickUndo}>
                        {gettext('Undo')}
                    </ActionButton>
                );
            }
            // A kept original is still a string to translate, so its editor says so
            buttons.push(
                <ActionButton key="edit" onClick={onClickEdit}>
                    {translation && !isKeptOriginal
                        ? gettext('Edit')
                        : gettext('Translate')}
                </ActionButton>
            );
        }

        value = <p>{translation && translation.value}</p>;
    }

    let className = 'complete';
    if (!translation) {
        className = 'incomplete';
    } else if (translation.isErrored) {
        className = 'errored';
    } else if (isOutdated) {
        className = 'outdated';
    }

    let valueClassName = '';
    if (segment.contentPath === 'title') {
        valueClassName = 'title';
    }

    return (
        <li className={className}>
            <SegmentFieldPath labels={segment.location.subFieldPath} />
            <SegmentSource className={valueClassName}>
                {translation && translation.sourceDiff.length > 0 ? (
                    <SourceDiff pieces={translation.sourceDiff} />
                ) : (
                    segment.source
                )}
            </SegmentSource>
            {showEarlier ? (
                <EarlierTranslation>
                    <EarlierTranslationLabel>
                        {gettext('Earlier translation of the whole paragraph')}
                    </EarlierTranslationLabel>
                    {segment.earlierTranslation}
                </EarlierTranslation>
            ) : null}
            <SegmentValue>{value}</SegmentValue>
            <SegmentToolbar>
                <li>
                    <CommentGroups>
                        {note}
                        <CommentGroup>
                            {comment}
                            {buttons}
                        </CommentGroup>
                    </CommentGroups>
                </li>
            </SegmentToolbar>
        </li>
    );
};

interface EditorSynchronisedValueSegmentProps {
    adminBaseUrl: string;
    segment: SynchronisedValueSegment;
    override?: SegmentOverride;
    sourceLocale: Locale;
    isLocked: boolean;
    isEditing: boolean;
    setIsEditing(editing: boolean): void;
    dispatch: React.Dispatch<EditorAction>;
    csrfToken: string;
}

const EditorSynchronisedValueSegment: FunctionComponent<
    EditorSynchronisedValueSegmentProps
> = ({
    adminBaseUrl,
    segment,
    override,
    sourceLocale,
    isLocked,
    isEditing,
    setIsEditing,
    dispatch,
    csrfToken,
}) => {
    let comment = <></>;
    let buttons: React.ReactFragment[] = [];
    let value: React.ReactFragment = <></>;

    if (override) {
        comment = (
            <>
                {override.comment}
                {override.isErrored ? (
                    <Icon name="warning" className="icon--red" />
                ) : (
                    <Icon name="check" className="icon--green" />
                )}
            </>
        );
    } else {
        comment = (
            <>
                {gettext('Uses %s version').replace(
                    '%s',
                    sourceLocale.displayName
                )}{' '}
                <Icon name="check" className="icon--green" />
            </>
        );
    }

    const widget = segment.location.widget;
    if (widget.type == 'text') {
        const [editingValue, setEditingValue] = React.useState(
            (override && override.value) || segment.value
        );

        if (isEditing && !isLocked) {
            const onClickSave = () => {
                setIsEditing(false);
                saveOverride(segment, editingValue, csrfToken, dispatch);
            };

            const onClickCancel = () => {
                setIsEditing(false);
            };

            buttons = [
                <ActionButton onClick={onClickCancel}>
                    {gettext('Cancel')}
                </ActionButton>,
                <ActionButton onClick={onClickSave}>
                    {gettext('Save')}
                </ActionButton>,
            ];

            value = (
                <SingleLineTextArea
                    onChange={setEditingValue}
                    onHitEnter={onClickSave}
                    value={editingValue}
                    focusOnMount={true}
                />
            );
        } else {
            const onClickEdit = () => {
                setIsEditing(true);
                setEditingValue((override && override.value) || segment.value);
            };

            if (!isLocked) {
                buttons.push(
                    <ActionButton onClick={onClickEdit}>
                        {gettext('Edit')}
                    </ActionButton>
                );
            }

            value = <p>{(override && override.value) || segment.value}</p>;
        }
    } else if (widget.type == 'page_chooser') {
        const onClickChangePage = () => {
            (window as any).ModalWorkflow({
                url: (window as any).chooserUrls.pageChooser,
                urlParams: {
                    page_type: widget.allowed_page_types.join(','),
                },
                onload: (window as any).PAGE_CHOOSER_MODAL_ONLOAD_HANDLERS,
                responses: {
                    pageChosen: function (responseData: any) {
                        saveOverride(
                            segment,
                            responseData.id,
                            csrfToken,
                            dispatch
                        );
                    },
                },
            });
        };
        if (!isLocked) {
            buttons.push(
                <ActionButton onClick={onClickChangePage}>
                    {gettext('Change page')}
                </ActionButton>
            );
        }

        value = (
            <PageChooser
                adminBaseUrl={adminBaseUrl}
                pageId={(override && override.value) || segment.value}
            />
        );
    } else if (widget.type == 'image_chooser') {
        const onClickChangeImage = () => {
            (window as any).ModalWorkflow({
                url: (window as any).chooserUrls.imageChooser,
                onload: (window as any).IMAGE_CHOOSER_MODAL_ONLOAD_HANDLERS,
                responses: {
                    chosen: function (responseData: any) {
                        saveOverride(
                            segment,
                            responseData.id,
                            csrfToken,
                            dispatch
                        );
                    },
                },
            });
        };
        if (!isLocked) {
            buttons.push(
                <ActionButton onClick={onClickChangeImage}>
                    {gettext('Change image')}
                </ActionButton>
            );
        }

        value = (
            <ImageChooser
                adminBaseUrl={adminBaseUrl}
                imageId={(override && override.value) || segment.value}
            />
        );
    } else if (widget.type == 'document_chooser') {
        const onClickChangeDocument = () => {
            (window as any).ModalWorkflow({
                url: (window as any).chooserUrls.documentChooser,
                onload: (window as any).DOCUMENT_CHOOSER_MODAL_ONLOAD_HANDLERS,
                responses: {
                    chosen: function (responseData: any) {
                        saveOverride(
                            segment,
                            responseData.id,
                            csrfToken,
                            dispatch
                        );
                    },
                },
            });
        };
        if (!isLocked) {
            buttons.push(
                <ActionButton onClick={onClickChangeDocument}>
                    {gettext('Change document')}
                </ActionButton>
            );
        }

        value = (
            <DocumentChooser
                adminBaseUrl={adminBaseUrl}
                documentId={(override && override.value) || segment.value}
            />
        );
    } else if (widget.type == 'snippet_chooser') {
        const onClickChangeSnippet = () => {
            const modalOnloadFactory = new (
                window as any
            ).ChooserModalOnloadHandlerFactory();
            (window as any).ModalWorkflow({
                url: widget.chooser_url,
                onload: modalOnloadFactory.getOnLoadHandlers(),
                responses: {
                    chosen: function (responseData: any) {
                        saveOverride(
                            segment,
                            responseData.id,
                            csrfToken,
                            dispatch
                        );
                    },
                },
            });
        };
        if (!isLocked) {
            buttons.push(
                <ActionButton onClick={onClickChangeSnippet}>
                    {gettext('Change %s').replace(
                        '%s',
                        widget.snippet_model.verbose_name
                    )}
                </ActionButton>
            );
        }

        value = (
            <SnippetChooser
                adminBaseUrl={adminBaseUrl}
                snippetModel={widget.snippet_model}
                snippetId={(override && override.value) || segment.value}
            />
        );
    } else {
        value = <p>{segment.value}</p>;
    }

    if (override) {
        const onClickUseEnglishVersion = () => {
            deleteOverride(segment, csrfToken, dispatch);
        };
        buttons.push(
            <ActionButton onClick={onClickUseEnglishVersion}>
                {gettext('Revert to %s version').replace(
                    '%s',
                    sourceLocale.displayName
                )}
            </ActionButton>
        );
    }

    let className = '';
    if (override && override.isErrored) {
        className = 'errored';
    }

    return (
        <li className={className}>
            <SegmentFieldPath labels={segment.location.subFieldPath} />
            <SegmentValue>{value}</SegmentValue>
            <SegmentToolbar>
                <li>{comment}</li>
                {buttons.map((button) => (
                    <li>{button}</li>
                ))}
            </SegmentToolbar>
        </li>
    );
};

interface EditorRelatedObjectSegmentProps {
    segment: RelatedObjectSegment;
}

const EditorRelatedObjectSegment: FunctionComponent<
    EditorRelatedObjectSegmentProps
> = ({ segment }) => {
    const openEditUrl = () => {
        if (segment.dest) {
            window.open(segment.dest.editUrl);
        }
    };

    const openCreateTranslationRequestUrl = () => {
        if (!!segment.source && segment.source.createTranslationRequestUrl) {
            window.open(segment.source.createTranslationRequestUrl);
        }
    };

    let message = <></>;

    if (segment.dest) {
        if (segment.translationProgress !== null) {
            // Translated with Wagtail localize. Show progress
            message = (
                <>
                    {segment.translationProgress.translatedSegments} /{' '}
                    {segment.translationProgress.totalSegments}{' '}
                    {gettext('segments translated')}
                    {segment.translationProgress.translatedSegments ==
                        segment.translationProgress.totalSegments && (
                        <Icon name="check" className="icon--green" />
                    )}
                </>
            );
        } else {
            // Segment translated without Wagtail localize. Just show a check
            message = <Icon name="check" className="icon--green" />;
        }
    } else {
        // Not translated
        message = (
            <>
                {gettext('Not translated')}{' '}
                <Icon name="warning" className="icon--red" />
            </>
        );
    }

    return (
        <li>
            <SegmentFieldPath labels={segment.location.subFieldPath} />
            <SegmentValue>
                <p>
                    {segment.source
                        ? segment.source.title
                        : gettext('[DELETED]')}
                </p>
            </SegmentValue>
            <SegmentToolbar>
                <li>{message}</li>
                <li>
                    {segment.dest && segment.dest.editUrl && (
                        <ActionButton onClick={openEditUrl}>
                            {gettext('Edit')}
                        </ActionButton>
                    )}
                    {!segment.dest &&
                        !!segment.source &&
                        segment.source.createTranslationRequestUrl && (
                            <ActionButton
                                onClick={openCreateTranslationRequestUrl}
                            >
                                {gettext('Translate')}
                            </ActionButton>
                        )}
                </li>
            </SegmentToolbar>
        </li>
    );
};

interface EditorSegmentListProps extends EditorProps, EditorState {
    // Segment id -> the segments sharing its row, see `twinIdsByStringSegment`
    twinIds: Map<number, number[]>;
    dispatch: React.Dispatch<EditorAction>;
    csrfToken: string;
}

const EditorSegmentList: FunctionComponent<EditorSegmentListProps> = ({
    adminBaseUrl,
    object: { isLocked },
    sourceLocale,
    segments,
    stringTranslations,
    segmentOverrides,
    editingSegments,
    twinIds,
    dispatch,
    csrfToken,
}) => {
    // Group segments by field/block
    const segmentsByFieldBlock: Map<string, Segment[]> = new Map();
    segments.forEach((segment) => {
        const field = segment.location.field;
        const blockId = segment.location.blockId || 'null';
        const key = `${field}/${blockId}`;

        let list = segmentsByFieldBlock.get(key);
        if (!list) {
            list = [];
            segmentsByFieldBlock.set(key, list);
        }

        list.push(segment);
    });

    const segmentRendered = Array.from(segmentsByFieldBlock.entries()).map(
        ([fieldBlock, blockSegments]) => {
            const setEditingMode = (segmentId: number, editing: boolean) => {
                dispatch({
                    type: 'set-editing-mode',
                    segmentId,
                    editing,
                });
            };

            // Render segments in field/block
            const segmentsRendered = blockSegments.map((segment) => {
                switch (segment.type) {
                    case 'string': {
                        return (
                            <EditorStringSegment
                                key={segmentKey(segment)}
                                segment={segment}
                                twinIds={
                                    twinIds.get(segment.id) ?? [segment.id]
                                }
                                translation={stringTranslations.get(segment.id)}
                                isLocked={isLocked}
                                isEditing={editingSegments.has(segment.id)}
                                setIsEditing={(editing: boolean) =>
                                    setEditingMode(segment.id, editing)
                                }
                                dispatch={dispatch}
                                csrfToken={csrfToken}
                            />
                        );
                    }
                    case 'synchronised_value': {
                        return (
                            <EditorSynchronisedValueSegment
                                key={segmentKey(segment)}
                                adminBaseUrl={adminBaseUrl}
                                segment={segment}
                                override={segmentOverrides.get(segment.id)}
                                sourceLocale={sourceLocale}
                                isLocked={isLocked}
                                isEditing={editingSegments.has(segment.id)}
                                setIsEditing={(editing: boolean) =>
                                    setEditingMode(segment.id, editing)
                                }
                                dispatch={dispatch}
                                csrfToken={csrfToken}
                            />
                        );
                    }
                    case 'related_object': {
                        return (
                            <EditorRelatedObjectSegment
                                key={segmentKey(segment)}
                                segment={segment}
                            />
                        );
                    }
                }
            });

            return (
                <li key={fieldBlock}>
                    <BlockLabel>{blockSegments[0].location.field}</BlockLabel>
                    <BlockSegments>{segmentsRendered}</BlockSegments>
                </li>
            );
        }
    );

    return <SegmentList>{segmentRendered}</SegmentList>;
};

export default EditorSegmentList;
