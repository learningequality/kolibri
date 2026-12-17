import { render, screen, waitFor, within } from '@testing-library/vue';
import SafeMarkdown from '../index';

describe('SafeMarkdown', () => {
  beforeEach(() => {
    jest
      .spyOn(Element.prototype, 'getBoundingClientRect')
      .mockReturnValue({ width: 77, height: 23 });
  });

  afterEach(() => jest.restoreAllMocks());

  it('preserves whitespace-only code', () => {
    const { container } = render(SafeMarkdown, { props: { text: '```\n   \n```' } });
    expect([...container.querySelector('code').textContent]).toEqual([...'   \n']);
  });

  it('keeps formulas in image descriptions', () => {
    const description = 'literal $x$';
    render(SafeMarkdown, { props: { text: `![${description}](/image)` } });
    expect(screen.getByRole('img', { name: description })).toBeInTheDocument();
  });

  it.each([
    [String.raw`$x = \$5$`, /^x\s*=\s*\$5$/],
    [String.raw`$$a\$$$`, /^a\$$/],
    [String.raw`$$\text{cost} = 5\$$$`, /^cost\s*=\s*5\$$/],
    [String.raw`\(a\\)b\)`, /^a\s*\)\s*b$/],
    [String.raw`\[a\\]b\]`, /^a\s*]\s*b$/],
  ])('skips an escaped closer in %j', async (text, mathText) => {
    render(SafeMarkdown, { props: { text } });
    const formulas = await screen.findAllByRole('math', { hidden: true });
    expect(formulas).toHaveLength(1);
    expect(formulas[0]).toHaveTextContent(mathText);
  });

  it.each([String.raw`$a\\$ then`, String.raw`\(a\\\) then`, String.raw`$$a\\$$`])(
    'closes the formula after an escaped backslash in %j',
    async text => {
      const { container } = render(SafeMarkdown, { props: { text } });
      const formulas = await screen.findAllByRole('math', { hidden: true });
      expect(formulas).toHaveLength(1);
      expect(formulas[0]).toHaveTextContent(/^a$/);
      expect(container).not.toHaveTextContent(/[$\\]/);
    },
  );

  it('renders MathML on mount once another instance has loaded TeX', async () => {
    render(SafeMarkdown, { props: { text: '$x$' } });
    await screen.findByRole('math', { hidden: true });

    const { container } = render(SafeMarkdown, { props: { text: '$y$' } });
    expect(within(container).getByRole('math', { hidden: true })).toHaveTextContent('y');
  });

  it('preserves newlines after TeX comments', async () => {
    render(SafeMarkdown, { props: { text: '$$x % comment\n+y$$' } });
    expect(await screen.findByRole('math', { hidden: true })).toHaveTextContent(/x\s*\+\s*y/);
  });

  it('renders surrounding Markdown when a formula throws', async () => {
    const { container, updateProps } = render(SafeMarkdown, { props: { text: 'Good $x$' } });
    await screen.findByRole('math', { hidden: true });
    await updateProps({ text: 'Before $\\unicode{x110000}$ after\n\n**Next**' });
    expect(container).toHaveTextContent('Before \\unicode{x110000} after');
    expect(container.querySelector('strong')).toHaveTextContent('Next');
  });

  it('renders a left-to-right formula in an authored right-to-left paragraph', async () => {
    const { container } = render(SafeMarkdown, { props: { text: 'مرحبا $x$ نهاية' } });
    const math = await screen.findByRole('math', { hidden: true });
    expect(container.firstElementChild).toHaveAttribute('dir', 'auto');
    expect(math.parentElement.closest('[dir]')).toBe(container.firstElementChild);
    expect(math.attributes.dir.value).toBe('ltr');
  });

  it('resets equation labels between renders', async () => {
    const { updateProps } = render(SafeMarkdown, {
      props: { text: '$$x+1\\tag{1}\\label{answer}$$' },
    });
    await screen.findByRole('math', { hidden: true });
    await updateProps({ text: '$$y+1\\tag{1}\\label{answer}$$' });
    await waitFor(() =>
      expect(screen.getByRole('math', { hidden: true })).toHaveTextContent(/^\(1\)y\s*\+\s*1$/),
    );
    const math = screen.getByRole('math', { hidden: true });
    expect(math.querySelector('[id]')).not.toBeNull();
    expect(math.querySelector('merror')).toBeNull();
  });

  it('renders plain text', () => {
    const { container } = render(SafeMarkdown, { props: { text: 'Plain text' } });
    expect(container).toHaveTextContent('Plain text');
  });

  it('renders Markdown headings', () => {
    render(SafeMarkdown, { props: { text: '## Heading' } });
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent('Heading');
  });

  it.each(['$x$', '$$x$$', '\\(x\\)', '\\( x \\)', '$$\nx\n$$'])(
    'renders %s as left-to-right MathML',
    async text => {
      render(SafeMarkdown, { props: { text } });
      const math = await screen.findByRole('math', { hidden: true });
      expect(math.attributes.dir.value).toBe('ltr');
      expect(math.closest('[aria-hidden="true"]')).toBeNull();
    },
  );

  it.each(['\\[x\\]', '\\[\nx\n\\]'])('renders standalone %s outside a paragraph', async text => {
    render(SafeMarkdown, { props: { text } });
    const math = await screen.findByRole('math', { hidden: true });
    expect(math.closest('p')).toBeNull();
    expect(math.attributes.dir.value).toBe('ltr');
    expect(math.closest('[aria-hidden="true"]')).toBeNull();
  });

  it.each([
    ['$x$', 'inline'],
    ['$$x$$', 'block'],
    ['$$ x $$', 'block'],
    ['\\(x\\)', 'inline'],
    ['\\( x \\)', 'inline'],
    ['\\[x\\]', 'block'],
  ])('renders %s mid-sentence as %s math', async (formula, display) => {
    render(SafeMarkdown, { props: { text: `Before ${formula} after` } });
    const math = await screen.findByRole('math', { hidden: true });
    expect(math).toHaveTextContent('x');
    expect(math.getAttribute('display') || 'inline').toBe(display);
    expect(math.closest('p')).toHaveTextContent(/^Before\s+x\s+after$/);
  });

  it.each([
    ['$$E = mc^2$$.\n\nMore **text**', /^E\s*=\s*mc2\.$/, 'text'],
    ['$$E = mc^2$$,\nwhere $m$ is **mass**.', /^E\s*=\s*mc2,\s*where\s*m\s*is mass\.$/, 'mass'],
    ['\\[ E = mc^2 \\],\nwhere $m$ is **mass**.', /^E\s*=\s*mc2,\s*where\s*m\s*is mass\.$/, 'mass'],
  ])(
    'renders the rest of %j after a display formula and punctuation',
    async (text, paragraph, strong) => {
      const { container } = render(SafeMarkdown, { props: { text } });
      const [formula] = await screen.findAllByRole('math', { hidden: true });
      expect(formula).toHaveTextContent(/^E\s*=\s*mc2$/);
      expect(formula.attributes.display.value).toBe('block');
      expect(formula.closest('p')).toHaveTextContent(paragraph);
      expect(container.querySelector('strong')).toHaveTextContent(strong);
    },
  );

  it('closes a display formula in a list item on a line indented past the item', async () => {
    const { container } = render(SafeMarkdown, {
      props: { text: '1. Step:\n   $$\n   x\n\n   y\n      $$\n\nMore **text**' },
    });
    const formulas = await screen.findAllByRole('math', { hidden: true });
    expect(formulas).toHaveLength(1);
    expect(formulas[0]).toHaveTextContent(/^x\s*y$/);
    expect(formulas[0].attributes.display.value).toBe('block');
    expect(container.querySelector('li')).not.toHaveTextContent('$$');
  });

  it.each([
    '$$\nx\n    $$\n\nMore **text**',
    '$$\nx\n$$\u00a0\n\nMore **text**',
    '$$\nx\n$$\f\n\nMore **text**',
  ])('renders the rest of %j after a closing line the plugin skips', async text => {
    const { container } = render(SafeMarkdown, { props: { text } });
    expect(container.querySelector('strong')).toHaveTextContent(/^text$/);
    expect(container.querySelector('strong').closest('math')).toBeNull();
  });

  it('renders the rest of the text after a lone $$', () => {
    const { container } = render(SafeMarkdown, { props: { text: '$$\n\nMore **text**' } });
    expect(container.querySelector('p')).toHaveTextContent(/^\$\$$/);
    expect(container.querySelector('strong')).toHaveTextContent('text');
  });

  it.each(['$unclosed', '$3 and $4', '$20,000', '**unclosed'])('preserves %s', text => {
    const { container } = render(SafeMarkdown, { props: { text } });
    expect(container).toHaveTextContent(text);
  });

  it('escapes raw HTML', () => {
    const { container } = render(SafeMarkdown, { props: { text: '<b>Raw</b>' } });
    expect(container).toHaveTextContent('<b>Raw</b>');
    expect(container.querySelector('b')).toBeNull();
  });

  it('preserves formula source inside code', () => {
    const { container } = render(SafeMarkdown, { props: { text: '`$x$`' } });
    expect(container.querySelector('code')).toHaveTextContent('$x$');
  });

  it('keeps spaces between formatted words', () => {
    const { container } = render(SafeMarkdown, { props: { text: '**a** *b*' } });
    expect(container.querySelector('p > strong')).toHaveTextContent(/^a$/);
    expect(container.querySelector('p > em')).toHaveTextContent(/^b$/);
    expect(container.textContent.trim()).toBe('a b');
  });

  it('keeps color definitions within a render', async () => {
    const { container, updateProps } = render(SafeMarkdown, {
      props: { text: String.raw`$\definecolor{red}{RGB}{0,128,0}x$ $\color{red}{y}$` },
    });
    expect(await screen.findAllByRole('math', { hidden: true })).toHaveLength(2);
    expect(container.querySelector('[mathcolor]').attributes.mathcolor.value).toBe('#008000');
    await updateProps({ text: String.raw`$\color{red}{x}$` });
    expect(container.querySelector('[mathcolor]').attributes.mathcolor.value).toBe('red');
  });

  it('links each equation reference to its own component', async () => {
    const text = String.raw`$$x+1\tag{1}\label{answer}$$

See $\eqref{answer}$`;
    const first = render(SafeMarkdown, { props: { text } });
    const second = render(SafeMarkdown, { props: { text } });
    expect(await screen.findAllByRole('math', { hidden: true })).toHaveLength(4);
    const equationIds = [first, second].map(({ container }) => {
      const equation = container.querySelector('math [id]');
      const href = container.querySelector('math [href]').getAttribute('href');
      expect(decodeURIComponent(href)).toBe('#' + equation.id);
      return equation.id;
    });
    expect(new Set(equationIds).size).toBe(2);
  });

  it('isolates the direction of failed TeX', async () => {
    const { container } = render(SafeMarkdown, {
      props: { text: String.raw`$x$ $\unicode{x110000}$ مرحبا` },
    });
    await screen.findByRole('math', { hidden: true });
    const source = container.querySelector('p > span[dir]');
    expect(source).toHaveTextContent(String.raw`\unicode{x110000}`);
    expect(source).toHaveAttribute('dir', 'ltr');
  });

  it('resets tag forms between renders', async () => {
    const { updateProps } = render(SafeMarkdown, {
      props: { text: String.raw`$$\newtagform{b}{[}{]}\usetagform{b}x\tag{1}$$` },
    });
    expect(await screen.findByRole('math', { hidden: true })).toHaveTextContent('[1]');
    await updateProps({ text: String.raw`$$\newtagform{b}{[}{]}y\tag{1}$$` });
    const math = screen.getByRole('math', { hidden: true });
    expect(math).toHaveTextContent('(1)');
    expect(math.querySelector('merror')).toBeNull();
  });

  it('parses Markdown punctuation inside math as TeX', async () => {
    const { container } = render(SafeMarkdown, { props: { text: '$x_1*y_2$' } });
    expect(await screen.findByRole('math', { hidden: true })).toHaveTextContent(
      /x\s*1\s*∗\s*y\s*2/,
    );
    expect(container.querySelector('em, strong')).toBeNull();
  });

  it.each([
    ['$\\unknown$', '\\unknown'],
    ['$\\frac{1}{$', '\\frac{1}{'],
  ])('renders %s alongside the next paragraph', async (formula, expected) => {
    const { container } = render(SafeMarkdown, { props: { text: `${formula}\n\n**Next**` } });
    expect(await screen.findByRole('math', { hidden: true })).toHaveTextContent(expected);
    expect(container.querySelector('strong')).toHaveTextContent('Next');
  });

  it('renders a chemical formula with a subscript', async () => {
    render(SafeMarkdown, { props: { text: '$\\ce{H2O}$' } });
    const math = await screen.findByRole('math', { hidden: true });
    const visibleTokens = Array.from(math.querySelectorAll('mi, mn, mo, mtext')).filter(
      token => !token.closest('mphantom'),
    );
    expect(visibleTokens.map(token => token.textContent)).toEqual(['H', '2', 'O']);
    expect(math.querySelector('msub').children[1]).toHaveTextContent(/^2$/);
  });

  it('keeps an empty prescript slot', async () => {
    render(SafeMarkdown, { props: { text: '$\\prescript{14}{}{C}$' } });
    const math = await screen.findByRole('math', { hidden: true });
    const [base, prescripts, presubscript, presuperscript] =
      math.querySelector('mmultiscripts').children;
    expect(base).toHaveTextContent('C');
    expect(prescripts.tagName.toLowerCase()).toBe('mprescripts');
    expect(presubscript).toHaveTextContent('');
    expect([presuperscript.tagName.toLowerCase(), presuperscript.textContent]).toEqual([
      'mn',
      '14',
    ]);
  });

  it('keeps MathML spacing', async () => {
    render(SafeMarkdown, { props: { text: '$a~b\\quad c$' } });
    const math = await screen.findByRole('math', { hidden: true });
    expect([...math.querySelector('mtext').textContent]).toEqual(['\u00a0']);
    const spaceWidth = math.querySelector('mspace').getAttribute('width');
    expect(spaceWidth).toBe('1em');
  });

  it('keeps a space between formulas', async () => {
    const { container } = render(SafeMarkdown, { props: { text: '$x$ $y$' } });
    expect(await screen.findAllByRole('math', { hidden: true })).toHaveLength(2);
    expect(container.textContent.trim()).toBe('x y');
  });

  it('does not render JavaScript links from TeX', async () => {
    render(SafeMarkdown, { props: { text: '$\\href{javascript:void(0)}{x}$' } });
    const math = await screen.findByRole('math', { hidden: true });
    expect(math).toHaveTextContent(String.raw`\href`);
    expect(math.querySelector('[href^="javascript:"]')).toBeNull();
  });

  it('drops a JavaScript href from MathML tokens generated from TeX', async () => {
    const text = String.raw`$\mmlToken{mi}[href="javascript:void(0)"]{x}$`;
    render(SafeMarkdown, { props: { text } });

    const math = await screen.findByRole('math', { hidden: true });
    const identifier = math.querySelector('mi');
    expect(identifier).toHaveTextContent(/^x$/);
    const href = identifier.getAttribute('href');
    expect(href).toBeNull();
  });
});
