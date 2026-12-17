import { migrateItem } from '../../../../kolibri/plugins/perseus_viewer/frontend/itemMigration';
import { scoredWidgetIds } from '../../../../kolibri/plugins/perseus_viewer/frontend/scoring';
import { isValidUserInput } from '../../../../kolibri/plugins/perseus_viewer/frontend/userInputValidation';
import fixtures from '../__fixtures__/perseus';

function createPackageFiles(files) {
  const assets = Object.entries(files).map(([path, data]) => {
    const match = /^data:([^,;]+);base64,([A-Za-z0-9+/]*={0,2})$/.exec(data);
    if (!match || match[0] !== data) throw new Error('Invalid base64 asset');
    const [, type, encoded] = match;
    const bytes = Uint8Array.from(atob(encoded), character => character.charCodeAt(0));
    return [path, new Blob([bytes], { type })];
  });
  return Object.fromEntries(assets.map(([path, blob]) => [path, URL.createObjectURL(blob)]));
}

function migratedQuestion(item) {
  return migrateItem(item ?? {}).value.question;
}

export default {
  id: 'perseus',
  title: 'Perseus',
  preset: 'exercise',
  fixtures,
  createPackageFiles,
  itemData: (fixture, source, packageFiles) => ({
    perseusItemString: source,
    packageFiles,
    sourceId: fixture.id,
    emitProgrammaticInteractions: true,
  }),
  widgetIds: item => scoredWidgetIds(migratedQuestion(item)),
  validAnswer: (item, id, answer) =>
    answer !== undefined && isValidUserInput(migratedQuestion(item).widgets?.[id], answer),
  readAnswers: result => result?.answerState?.userInput || {},
  answerState: userInput => ({ userInput }),
  remountState: (attempt, showAnswer) =>
    showAnswer ? { hintsVisible: attempt.hintsVisible } : attempt,
};
