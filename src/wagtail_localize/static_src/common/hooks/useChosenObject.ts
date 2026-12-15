import React from 'react';

export interface ChosenObject<T> {
    info: T | null;
    // The API answered with an error: the chosen object no longer exists
    isMissing: boolean;
}

// Fetches the details of a chosen object (image, page, ...) from the admin API.
// A failed lookup is reported as `isMissing` instead of being fed to the
// chooser as if it were the object.
export const useChosenObject = <T>(url: string | null): ChosenObject<T> => {
    const [state, setState] = React.useState<ChosenObject<T>>({
        info: null,
        isMissing: false,
    });

    React.useEffect(() => {
        setState({ info: null, isMissing: false });

        if (!url) {
            return;
        }

        let isCurrent = true;
        fetch(url)
            .then((response) =>
                response.ok ? response.json() : Promise.reject(response)
            )
            .then(
                (info: T) => isCurrent && setState({ info, isMissing: false })
            )
            .catch(
                () => isCurrent && setState({ info: null, isMissing: true })
            );

        return () => {
            isCurrent = false;
        };
    }, [url]);

    return state;
};
