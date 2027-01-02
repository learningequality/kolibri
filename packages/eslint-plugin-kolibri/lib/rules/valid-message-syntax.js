'use strict';

const { findVariable, getPropertyName, getStaticValue } = require('@eslint-community/eslint-utils');
const parser = require('intl-messageformat-parser');

function getMessagesObject(node, scope) {
  if (node?.type === 'Identifier') {
    const definition = findVariable(scope, node)?.defs[0];
    node = definition?.type === 'Variable' ? definition.node.init : null;
  }
  return node?.type === 'ObjectExpression' ? node : null;
}

function getMessageNode(node) {
  if (node.type !== 'ObjectExpression') {
    return node;
  }
  return node.properties.find(
    property => property.type === 'Property' && getPropertyName(property) === 'message',
  )?.value;
}

const create = context => {
  function checkMessages(node) {
    const scope = context.sourceCode.getScope(node);
    const messages = getMessagesObject(node, scope);
    if (!messages) {
      return;
    }
    for (const property of messages.properties) {
      const messageNode = property.type === 'Property' && getMessageNode(property.value);
      const message = messageNode && getStaticValue(messageNode, scope)?.value;
      if (typeof message !== 'string') {
        continue;
      }
      try {
        parser.parse(message);
      } catch (error) {
        context.report({
          node: messageNode,
          messageId: 'invalidSyntax',
          data: { message, error: error.message },
        });
      }
    }
  }

  return {
    'CallExpression[callee.name="createTranslator"][arguments.length>1]'(node) {
      checkMessages(node.arguments[1]);
    },
    'Property[key.name="$trs"]'(node) {
      checkMessages(node.value);
    },
  };
};

module.exports = {
  meta: {
    type: 'problem',
    docs: {
      description: 'Disallow translation messages that the app cannot parse',
    },
    schema: [],
    messages: {
      invalidSyntax: 'Invalid ICU message syntax in "{{message}}": {{error}}',
    },
  },
  create,
};
