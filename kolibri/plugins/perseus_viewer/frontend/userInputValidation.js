import { isSuccess, parseAndMigrateUserInputMap } from '@khanacademy/perseus-core';
import { getWidgetScorer, isWidgetScoreable } from '@khanacademy/perseus-score';
import isPlainObject from 'lodash/isPlainObject';

// perseus-core 42.5.1's parseAndMigrateUserInputMap accepts any label-image marker count and
// any dropdown number.
function hasMarkerPerRubricMarker(widget, userInput) {
  return userInput?.markers?.length === widget.options?.markers?.length;
}

function isDropdownChoice(choices, userInput) {
  const { value } = userInput ?? {};
  return Number.isInteger(value) && value >= 0 && value <= choices.length;
}

// perseus-core 42.5.1's parseAndMigrateUserInputMap parses a group's children by their id
// strings, not by their declared types.
function isValidGroupInput(widget, userInput) {
  return (
    isPlainObject(userInput) &&
    Object.entries(userInput).every(([id, childInput]) =>
      isValidChildInput(widget.options?.widgets?.[id], childInput),
    )
  );
}

function isValidChildInput(widget, userInput) {
  if (!widget || getWidgetScorer(widget.type) === null) {
    return false;
  }
  if (widget.type === 'group') {
    return isValidGroupInput(widget, userInput);
  }
  if (widget.type === 'label-image' && !hasMarkerPerRubricMarker(widget, userInput)) {
    return false;
  }
  const choices = widget.type === 'dropdown' && widget.options?.choices;
  if (choices && !isDropdownChoice(choices, userInput)) {
    return false;
  }
  return isSuccess(parseAndMigrateUserInputMap({ [`${widget.type} 1`]: userInput }));
}

export function isValidUserInput(widget, userInput) {
  return isWidgetScoreable(widget) && isValidChildInput(widget, userInput);
}
