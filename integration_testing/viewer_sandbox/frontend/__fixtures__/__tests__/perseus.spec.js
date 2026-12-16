import perseus from '../../viewers/perseus';
import fixtures from '../perseus';

describe('Perseus sandbox fixtures', () => {
  it('provides all six items', () => {
    expect(fixtures).toHaveLength(6);
  });

  it.each(['data:image/png;base64,a', 'data:image/png;base64,AA==,extra'])(
    'rejects %s before registering object URLs',
    invalid => {
      const original = URL.createObjectURL;
      const createObjectURL = jest.fn();
      URL.createObjectURL = createObjectURL;
      try {
        expect(() =>
          perseus.createPackageFiles({
            'first.png': 'data:image/png;base64,AA==',
            'second.png': invalid,
          }),
        ).toThrow();
        expect(createObjectURL).not.toHaveBeenCalled();
      } finally {
        URL.createObjectURL = original;
      }
    },
  );

  it.each(fixtures)('packages the assets referenced by $title', ({ item, files }) => {
    expect(JSON.parse(item)).toHaveProperty('question');
    const original = URL.createObjectURL;
    URL.createObjectURL = jest.fn(blob => `blob:${blob.size}`);
    let packageFiles;
    try {
      packageFiles = perseus.createPackageFiles(files);
    } finally {
      URL.createObjectURL = original;
    }
    const references = item.matchAll(/(web\+graphie:)?\$\{☣ LOCALPATH\}\/(images\/[\w.-]+)/g);
    for (const [, graphie, path] of references) {
      const paths = graphie ? [path + '.svg', path + '-data.json'] : [path];
      for (const assetPath of paths) {
        expect(packageFiles[assetPath]).toMatch(/^blob:[1-9]/);
      }
    }
  });
});
