declare module '@jspawn/qpdf-wasm' {
    export interface QpdfFileSystem {
        writeFile(path: string, data: Uint8Array): void;
        readFile(path: string): Uint8Array;
        unlink(path: string): void;
    }

    export interface QpdfModule {
        FS: QpdfFileSystem;
        callMain(args: string[]): number;
    }

    export interface QpdfInitOptions {
        locateFile?: (path: string, prefix?: string) => string;
    }

    export default function initQpdf(options?: QpdfInitOptions): Promise<QpdfModule>;
}
