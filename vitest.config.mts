import path from 'path';
import { defineConfig } from 'vitest/config';

export default defineConfig({
    resolve: {
        alias: {
            // webpack provides `gettext` as an external (the Django JS catalog)
            gettext: path.resolve(
                __dirname,
                'src/wagtail_localize/static_src/test/gettext.ts'
            ),
        },
    },
    test: {
        environment: 'jsdom',
        include: ['src/wagtail_localize/static_src/**/*.test.tsx'],
    },
});
