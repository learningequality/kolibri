import Sandbox from './iframeClient';

const parentOrigin = new URL(window.location.href).searchParams.get('origin');
const sandbox = new Sandbox({ parentOrigin });
window.sandbox = sandbox;
// For backwards compatibility - some code expects 'hashi'
window.hashi = sandbox;
console.log('Sandbox initialized!'); // eslint-disable-line no-console
