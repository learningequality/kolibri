import { render, screen } from '@testing-library/vue';
import SafeMarkdown from '../index';

let mockResolveTex;
const mockTexReady = new Promise(resolve => {
  mockResolveTex = resolve;
});

jest.mock('../tex', () => ({
  __esModule: true,
  then(resolve, reject) {
    return mockTexReady.then(() => resolve(jest.requireActual('../tex')), reject);
  },
}));

describe('SafeMarkdown TeX loading', () => {
  it('loads TeX when a formula appears and keeps the latest text', async () => {
    const probe = jest
      .spyOn(Element.prototype, 'getBoundingClientRect')
      .mockReturnValue({ width: 77, height: 23 });
    try {
      const { container, updateProps } = render(SafeMarkdown, { props: { text: 'Plain' } });
      expect(container).toHaveTextContent('Plain');

      await updateProps({ text: '$x$' });
      expect(container).toHaveTextContent('x');
      await updateProps({ text: 'Latest' });
      render(SafeMarkdown, { props: { text: 'Read $y$ then [continue](/next)' } });
      const link = screen.getByRole('link');
      link.focus();
      mockResolveTex();
      const math = await screen.findByRole('math', { hidden: true });
      expect(math).toHaveTextContent('y');
      expect(link).toHaveFocus();
      expect(container).toHaveTextContent('Latest');
      expect(container.querySelector('math')).toBeNull();
    } finally {
      probe.mockRestore();
    }
  });
});
