import { v4 as uuidv4 } from 'uuid';
import { events, MessageStatuses } from './base';

function isUndefined(x) {
  return typeof x === 'undefined';
}

/*
 * This class manages all message listening and sending from the postMessage
 * layer. All interfaces that need to message via the postMessage layer should
 * do so via an instance of this class.
 */

class Mediator {
  /**
   * Listen for messages on this window, and send them to the remote.
   * @param {Window} remote - The window messages are sent to
   * @param {object} [options] - Which messages to accept
   * @param {Window} [options.source] - The only window whose messages are handled.
   * Leave unset for a mediator that must also hear the content frame the sandbox hosts.
   * When set, a ported message whose event has no registered callback gets an error reply,
   * so this mediator must handle every ported message from `source`.
   * @param {string} [options.targetOrigin] - Origin passed to `remote.postMessage`.
   * Defaults to `window.location.origin`.
   * @param {string[]} [options.allowedOrigins] - The only origins whose messages are handled.
   * Leave unset to accept messages from any origin.
   */
  constructor(
    remote,
    { source = null, targetOrigin = window.location.origin, allowedOrigins = null } = {},
  ) {
    this.local = window;
    this.remote = remote;
    this.source = source;
    this.targetOrigin = targetOrigin;
    this.allowedOrigins = allowedOrigins ? new Set(allowedOrigins) : null;
    this.__boundHandleMessage = this.handleMessage.bind(this);
    this.local.addEventListener('message', this.__boundHandleMessage);
    this.__messageHandlers = {};
  }

  // Remove the window message listener and drop all registered handlers.
  destroy() {
    this.local.removeEventListener('message', this.__boundHandleMessage);
    this.__messageHandlers = {};
  }

  handleMessage(message) {
    if (this.source && message.source !== this.source) {
      return;
    }
    if (this.allowedOrigins && !this.allowedOrigins.has(message.origin)) {
      return;
    }
    const { nameSpace, event, data } = message.data || {};
    // nameSpace and event should be defined, otherwise, it's not our message!
    if (isUndefined(nameSpace) || isUndefined(event)) {
      return;
    }
    this.dispatch({ nameSpace, event, data, port: message.ports?.[0] });
  }

  // Run this mediator's own handlers for a message, without posting it to a window.
  dispatch({ nameSpace, event, data, port }) {
    const handlers = this.__messageHandlers[nameSpace]?.[event];
    if (port && this.source && !handlers?.length) {
      port.postMessage({ error: `No handler for ${nameSpace} ${event}` });
      return;
    }
    const args = port ? [data, port] : [data];
    if (handlers) {
      handlers.forEach(callback => {
        try {
          callback(...args);
        } catch (e) {
          /* eslint-disable no-console */
          console.debug(`Error while executing callback for ${nameSpace} for event ${event}`);
          console.debug(e);
          /* eslint-enable no-console */
        }
      });
    }
  }

  sendLocalMessage({ event, data, nameSpace } = {}) {
    this.local.postMessage({ event, data, nameSpace }, this.local.location.origin);
  }

  sendMessage({ event, data, nameSpace }) {
    this.remote.postMessage({ event, data, nameSpace }, this.targetOrigin);
  }

  request({ event, data, nameSpace }) {
    const { port1, port2 } = new MessageChannel();
    return new Promise((resolve, reject) => {
      port1.onmessage = ({ data: answer }) => {
        port1.close();
        if ('error' in answer) {
          reject(new Error(answer.error));
        } else {
          resolve(answer.result);
        }
      };
      this.remote.postMessage({ event, data, nameSpace }, this.targetOrigin, [port2]);
    });
  }

  // Send a request and resolve with the DATARETURNED reply carrying its message_id.
  sendMessageAwaitReply({ event, data, nameSpace }) {
    return new Promise((resolve, reject) => {
      const msgId = uuidv4();
      const self = this;
      function handler(message) {
        if (message.message_id === msgId && message.type === 'response') {
          if (message.status == MessageStatuses.SUCCESS) {
            resolve(message.data);
          } else if (message.status === MessageStatuses.FAILURE && message.err) {
            reject(message.err);
          } else {
            // Otherwise something unspecified happened
            reject();
          }
          try {
            self.removeMessageHandler({
              nameSpace,
              event: events.DATARETURNED,
              callback: handler,
            });
          } catch (e) {
            // eslint-disable-next-line no-console
            console.log(e);
          }
        }
      }
      this.registerMessageHandler({
        nameSpace,
        event: events.DATARETURNED,
        callback: handler,
      });
      data.message_id = msgId;
      this.sendMessage({ event, data, nameSpace });
    });
  }

  registerMessageHandler({ event, nameSpace, callback } = {}) {
    if (typeof callback !== 'function' || isUndefined(event) || isUndefined(nameSpace)) {
      return;
    }
    if (!this.__messageHandlers[nameSpace]) {
      this.__messageHandlers[nameSpace] = {};
    }
    if (!this.__messageHandlers[nameSpace][event]) {
      this.__messageHandlers[nameSpace][event] = [];
    }
    this.__messageHandlers[nameSpace][event].push(callback);
  }

  removeMessageHandler({ event, nameSpace, callback } = {}) {
    if (!this.__messageHandlers[nameSpace]) {
      return;
    }
    if (!this.__messageHandlers[nameSpace][event]) {
      return;
    }
    if (callback) {
      const index = this.__messageHandlers[nameSpace][event].indexOf(callback);
      if (index > -1) {
        return this.__messageHandlers[nameSpace][event].splice(index, 1);
      }
    }
    // no callback specified, remove all callbacks
    this.__messageHandlers[nameSpace][event] = [];
  }
}

export default Mediator;
