import {
  flattenScores,
  getWidgetScorer,
  getWidgetValidator,
  isWidgetScoreable,
} from '@khanacademy/perseus-score';
import { getWidgetIdsFromContent } from '@khanacademy/perseus-core';
import { isReadNumericResponse } from './numericResponses';

export function scoredWidgetIds(renderer) {
  const ids = new Set(getWidgetIdsFromContent(renderer?.content ?? ''));
  return [...ids].filter(id => isWidgetScoreable(renderer.widgets?.[id]));
}

function scoreWidget(widget, userInput, language) {
  if (widget.type === 'group') {
    return scoreGroup(widget.options, userInput, language);
  }
  return (
    getWidgetValidator(widget.type)?.(userInput, widget.options, language) ??
    getWidgetScorer(widget.type)?.(userInput, widget.options, language)
  );
}

function scoreWidgets(renderer, userInput, language) {
  const { widgets } = renderer;
  const scores = {};
  for (const id of scoredWidgetIds(renderer)) {
    // Perseus reads `1.234` as 1234 too where the decimal separator is `,`.
    const widgetLanguage = isReadNumericResponse(widgets, id, userInput[id]) ? 'en' : language;
    const score = scoreWidget(widgets[id], userInput[id], widgetLanguage);
    if (score != null) {
      scores[id] = score;
    }
  }
  return scores;
}

function scoreGroup(options, userInput, language) {
  return (
    getWidgetValidator('group')?.(userInput, options, language) ??
    flattenScores(scoreWidgets(options, userInput, language))
  );
}

// Mirrors perseus-score 10.0.1's `scoreQuestion`, `scoreWidgets` and `scoreGroup`, without
// `widgetScores`. All three pass one locale to every widget, group children included.
export function scoreItem(question, userInput, language) {
  return flattenScores(scoreWidgets(question, userInput, language));
}
