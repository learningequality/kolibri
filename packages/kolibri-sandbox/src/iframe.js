import Sandbox from './iframeClient';

// Kolibri puts its own origin in ?origin=. The param only filters out windows other
// than the framing parent: any site can frame this page and name itself there.
const parentOrigin = new URL(window.location.href).searchParams.get('origin');
const sandbox = new Sandbox({ parentOrigin });
window.sandbox = sandbox;
// For backwards compatibility - some code expects 'hashi'
window.hashi = sandbox;
console.log('Sandbox initialized!'); // eslint-disable-line no-console
