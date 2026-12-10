const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { createInterface } = require('node:readline');
const { runInNewContext } = require('node:vm');

const root = join(__dirname, '..');
const assets = join(root, '.assets', 'bergamot');
const supported = new Set(['en', 'ja', 'ko', 'zh']);
const alignment = { model: 256, lex: 64, vocab: 64, srcvocab: 64, trgvocab: 64 };
const config = [
    'beam-size: 1', 'normalize: 1.0', 'workspace: 128', 'max-length-break: 128',
    'mini-batch-words: 1024', 'quiet: true', 'quiet-translation: true',
    'gemm-precision: int8shiftAlphaAll', 'alignment: soft',
].join('\n');

function boot() {
    return new Promise((resolve, reject) => {
        const Module = {
            wasmBinary: readFileSync(join(assets, 'runtime.wasm')),
            print: () => {},
            printErr: console.error,
            onAbort: reason => reject(new Error(String(reason))),
            onRuntimeInitialized: () => resolve(Module),
        };
        const source = readFileSync(join(assets, 'runtime.js'), 'utf8');
        runInNewContext(source, {
            Module, console: { ...console, log: () => {} }, process, require, __dirname,
        }, { filename: 'bergamot-runtime.js' });
    });
}

function loadModel(runtime, pair) {
    const directory = join(root, 'node_modules', '@langle', `mt-${pair}`);
    const manifest = JSON.parse(readFileSync(join(directory, 'manifest.json'), 'utf8'));
    const files = {};
    for (const [role, file] of Object.entries(manifest.files)) {
        const bytes = Buffer.concat(file.parts.map(part => readFileSync(join(directory, part.path))));
        if (bytes.length !== file.size || createHash('sha256').update(bytes).digest('hex') !== file.sha256) {
            throw new Error(`Beschädigte Modelldatei: ${pair}/${role}`);
        }
        const buffer = new runtime.AlignedMemory(bytes.length, alignment[role]);
        buffer.getByteArrayView().set(bytes);
        files[role] = buffer;
    }

    // AlignedMemory is move-only in the v0.4.4 bindings.
    const vocabulary = new runtime.AlignedMemoryList();
    for (const role of ['vocab', 'srcvocab', 'trgvocab']) {
        if (files[role]) vocabulary.push_back(files[role]);
    }
    return new runtime.TranslationModel(config, files.model, files.lex, vocabulary, null);
}

async function main() {
    const runtime = await boot();
    const direct = loadModel(runtime, 'en-de');
    const service = new runtime.BlockingService({ cacheSize: 0 });
    let pivot;
    let pivotLanguage;

    async function translate(language, texts, html) {
        if (!supported.has(language) || !Array.isArray(texts) || texts.some(text => typeof text !== 'string')) {
            throw new Error('Ungültiger Übersetzungsauftrag.');
        }
        if (language !== 'en' && language !== pivotLanguage) {
            pivot?.delete();
            pivot = undefined;
            pivotLanguage = undefined;
            pivot = loadModel(runtime, `${language}-en`);
            pivotLanguage = language;
        }

        const sources = new runtime.VectorString();
        const options = new runtime.VectorResponseOptions();
        let results;
        try {
            for (const text of texts) {
                sources.push_back(text);
                options.push_back({ qualityScores: false, alignment: false, html });
            }
            results = language === 'en'
                ? service.translate(direct, sources, options)
                : service.translateViaPivoting(pivot, direct, sources, options);
            return texts.map((_, index) => {
                const result = results.get(index);
                try {
                    return result.getTranslatedText();
                } finally {
                    result.delete();
                }
            });
        } finally {
            results?.delete();
            options.delete();
            sources.delete();
        }
    }

    for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
        const request = JSON.parse(line);
        const translations = await translate(request.language, request.texts, request.html === true);
        process.stdout.write(JSON.stringify(translations) + '\n');
    }
    pivot?.delete();
    direct.delete();
    service.delete();
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
