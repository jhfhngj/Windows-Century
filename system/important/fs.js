import { WindowCreator, renderWindow, betterAlert } from "/system/ui/ui.js";

const API_BASE = "http://127.0.0.1:5000";
let fs;
let freshTemplate;
let writeQueue = Promise.resolve();

function normalizePath(path = "") {
    const parts = String(path).split("/").filter(Boolean);
    if (parts.some(part => part === "." || part === "..")) {
        throw new Error("Filesystem paths cannot contain '.' or '..' segments");
    }
    return `/${parts.join("/")}`;
}

function joinFullPath(path, name = "") {
    const normalizedPath = normalizePath(path);
    const normalizedName = String(name).replace(/^\/+|\/+$/g, "");
    if (normalizedName.split("/").some(part => part === "." || part === "..")) {
        throw new Error("Filesystem names cannot contain '.' or '..' segments");
    }
    return normalizePath(`${normalizedPath}/${normalizedName}`);
}

async function request(path, options) {
    const response = await fetch(`${API_BASE}${path}`, options);
    if (!response.ok) {
        const detail = await response.text();
        throw new Error(`Filesystem server ${path} failed (${response.status}): ${detail}`);
    }
    return response;
}

function parseFreshFilesystem(source) {
    try {
        return JSON.parse(source);
    } catch {
        // The legacy endpoint returns an object literal with template-string file contents.
        let position = 0;

        function skipWhitespace() {
            while (/\s/.test(source[position] || "")) position++;
        }

        function parseString() {
            const quote = source[position++];
            if (quote === '"') {
                const start = position - 1;
                let escaped = false;
                while (position < source.length) {
                    const character = source[position++];
                    if (escaped) {
                        escaped = false;
                    } else if (character === "\\") {
                        escaped = true;
                    } else if (character === '"') {
                        return JSON.parse(source.slice(start, position));
                    }
                }
                throw new Error("Unterminated string in /fresh-json response");
            }

            if (quote !== "`") {
                throw new Error("Expected a string in /fresh-json response");
            }

            let value = "";
            function isTemplateTerminator(end) {
                while (/\s/.test(source[end] || "")) end++;
                if (source[end] === "}") {
                    end++;
                    while (/\s/.test(source[end] || "")) end++;
                    return source[end] === "}" || source[end] === ";" || end === source.length;
                }
                if (source[end] !== ",") return false;
                end++;
                while (/\s/.test(source[end] || "")) end++;
                if (source[end] !== '"') return false;
                let escaped = false;
                for (end++; end < source.length; end++) {
                    if (escaped) {
                        escaped = false;
                    } else if (source[end] === "\\") {
                        escaped = true;
                    } else if (source[end] === '"') {
                        end++;
                        break;
                    }
                }
                while (/\s/.test(source[end] || "")) end++;
                return source[end] === ":";
            }

            while (position < source.length) {
                const character = source[position++];
                if (character === "`") {
                    if (isTemplateTerminator(position)) return value;
                    value += character;
                    continue;
                }
                if (character !== "\\") {
                    value += character;
                    continue;
                }

                if (position === source.length) {
                    throw new Error("Unterminated escape in /fresh-json response");
                }
                const escaped = source[position++];
                if (escaped === "\n") continue;
                if (escaped === "\r") {
                    if (source[position] === "\n") position++;
                    continue;
                }
                const escapes = {
                    "0": "\0",
                    "b": "\b",
                    "f": "\f",
                    "n": "\n",
                    "r": "\r",
                    "t": "\t",
                    "v": "\v"
                };
                value += escapes[escaped] ?? escaped;
            }
            throw new Error("Unterminated template string in /fresh-json response");
        }

        function parseObject() {
            position++;
            const result = {};
            skipWhitespace();
            while (source[position] !== "}") {
                const key = parseString();
                skipWhitespace();
                if (source[position++] !== ":") {
                    throw new Error("Expected ':' in /fresh-json response");
                }
                Object.defineProperty(result, key, {
                    value: parseValue(),
                    enumerable: true,
                    configurable: true,
                    writable: true
                });
                skipWhitespace();
                if (source[position] === "}") break;
                if (source[position++] !== ",") {
                    throw new Error("Expected ',' in /fresh-json response");
                }
                skipWhitespace();
            }
            if (source[position++] !== "}") {
                throw new Error("Unterminated object in /fresh-json response");
            }
            return result;
        }

        function parseValue() {
            skipWhitespace();
            if (source[position] === "{") return parseObject();
            return parseString();
        }

        skipWhitespace();
        const parsed = parseValue();
        skipWhitespace();
        if (source[position] === ";") {
            position++;
            skipWhitespace();
        }
        if (position !== source.length) {
            throw new Error("Unexpected content in /fresh-json response");
        }
        return parsed;
    }
}

function isFilesystem(value) {
    return value !== null && typeof value === "object"
        && value["/"] !== null && typeof value["/"] === "object";
}

async function fetchFreshFromServer() {
    const response = await request("/fresh-json");
    const fresh = parseFreshFilesystem(await response.text());
    if (!isFilesystem(fresh)) {
        throw new Error("The /fresh-json endpoint did not return a filesystem object");
    }
    return fresh;
}

async function fetchTreeFromServer() {
    const response = await request("/tree");
    const tree = await response.json();
    if (!isFilesystem(tree)) {
        throw new Error("The /tree endpoint did not return a filesystem object");
    }
    return tree;
}

function toLatin1(bytes) {
    const chunks = [];
    for (let offset = 0; offset < bytes.length; offset += 8192) {
        chunks.push(String.fromCharCode(...bytes.subarray(offset, offset + 8192)));
    }
    return chunks.join("");
}

function queueWrite(operation) {
    const pending = writeQueue.then(operation);
    writeQueue = pending.catch(error => {
        console.error("Filesystem server write failed:", error);
    });
    return pending;
}

async function writeToServer(fullPath, contents) {
    if (contents instanceof Uint8Array) {
        await request("/writeb", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: fullPath, op: "wb", towrite: toLatin1(contents) })
        });
        return;
    }

    await request("/write", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: fullPath, op: "w", towrite: String(contents ?? "") })
    });
}

async function deleteFromServer(fullPath) {
    await request("/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: fullPath })
    });
}

async function pushTreeToServer(node, currentPath = "") {
    for (const [name, value] of Object.entries(node)) {
        const fullPath = joinFullPath(currentPath, name);
        if (value !== null && typeof value === "object" && !(value instanceof Uint8Array)) {
            await pushTreeToServer(value, fullPath);
        } else {
            await writeToServer(fullPath, value);
        }
    }
}

async function saveFS(fsb = fs) {
    if (!isFilesystem(fsb)) {
        throw new Error("Cannot save an invalid filesystem");
    }

    await deleteFromServer("/");
    await pushTreeToServer(fsb["/"]);
}

function resolvePath(path) {
    const parts = normalizePath(path).split("/").filter(Boolean);
    let node = fs["/"];
    for (const part of parts) {
        if (node[part] === undefined || node[part] === null) {
            node[part] = {};
        }
        if (typeof node[part] !== "object" || node[part] instanceof Uint8Array) {
            throw new Error(`Not a directory: ${part}`);
        }
        node = node[part];
    }
    return node;
}

export function freshFS() {
    if (!freshTemplate) {
        throw new Error("The fresh filesystem has not loaded yet");
    }
    return JSON.parse(JSON.stringify(freshTemplate));
}

export function newFile(path, name, contents) {
    const normalizedPath = normalizePath(path);
    const dir = resolvePath(normalizedPath);
    dir[name] = contents;
    return queueWrite(() => writeToServer(joinFullPath(normalizedPath, name), contents));
}

export function readFile(path, name) {
    return resolvePath(path)[name];
}

export function removeFile(path, name) {
    const normalizedPath = normalizePath(path);
    const dir = resolvePath(normalizedPath);
    delete dir[name];
    return queueWrite(() => deleteFromServer(joinFullPath(normalizedPath, name)));
}

export function copyFile(path1, name1, path2, name2) {
    const value = resolvePath(path1)[name1];
    const destination = resolvePath(path2);
    destination[name2] = value;
    return queueWrite(() => writeToServer(joinFullPath(path2, name2), value));
}

export function renameFile(path, name, newName) {
    const normalizedPath = normalizePath(path);
    const dir = resolvePath(normalizedPath);
    const value = dir[name];
    dir[newName] = value;
    delete dir[name];
    return queueWrite(async () => {
        await writeToServer(joinFullPath(normalizedPath, newName), value);
        await deleteFromServer(joinFullPath(normalizedPath, name));
    });
}

export async function reinstall() {
    if (!freshTemplate) {
        throw new Error("Cannot reinstall because the fresh filesystem is unavailable");
    }
    fs = freshFS();
    await queueWrite(() => saveFS(fs));
}

export function listDir(path) {
    return Object.entries(resolvePath(path));
}

export function createDirTreeTo(path) {
    resolvePath(path);
}

export function removeDir(path) {
    const normalizedPath = normalizePath(path);
    if (normalizedPath === "/") {
        throw new Error("The filesystem root cannot be removed");
    }

    const parts = normalizedPath.split("/").filter(Boolean);
    const name = parts.pop();
    const parent = resolvePath(`/${parts.join("/")}`);
    delete parent[name];
    return queueWrite(() => deleteFromServer(normalizedPath));
}

export function splitFilenamePath(toSplit) {
    const parts = String(toSplit).split("/");
    const file = parts.pop();
    return [file, normalizePath(parts.join("/"))];
}

export function getStreamURL(path, name) {
    const fullPath = joinFullPath(path, name).replace(/^\//, "");
    return `${API_BASE}/stream/?filename=${encodeURIComponent(fullPath)}`;
}

console.log("fs.js loaded");
console.log("fs.js is loading Windows CY disk from the filesystem server...");

function safemode() {
    const win = new WindowCreator();
    win.newText("The filesystem could not be read from the server. Choose an option to recover.");
    win.newButton("Reinstall Windows Century", async function () {
        await reinstall();
        betterAlert("Reinstallation Complete.");
    });
    win.newButton("Restore from Backup", async function () {
        const input = document.createElement("input");
        input.type = "file";
        input.onchange = async () => {
            const file = input.files?.[0];
            if (!file) return;
            const restored = JSON.parse(await file.text());
            if (!isFilesystem(restored)) {
                throw new Error("The backup does not contain a valid filesystem");
            }
            fs = restored;
            await queueWrite(() => saveFS(fs));
            betterAlert("Restoration Complete.");
        };
        input.click();
    });
    win.newButton("Exit", function () {
        location.reload();
        win.remove();
    });
    renderWindow("Recovery Mode", win.output, innerWidth, innerHeight);
}

try {
    freshTemplate = await fetchFreshFromServer();
    fs = await fetchTreeFromServer();

    if (Object.keys(fs["/"]).length === 0) {
        fs = freshFS();
        await queueWrite(() => saveFS(fs));
    }
    document.getElementById("my nonfs text").remove()
} catch (error) {
    console.error("Filesystem server initialization failed:", error);
    fs = { "/": {} };
    safemode();
}

try {
    listDir("/");
    readFile("/", "bgtype");
} catch (error) {
    console.error("Filesystem validation failed:", error);
    safemode();
}

console.log("fs.js version", readFile("/", "CenturyFS"));
