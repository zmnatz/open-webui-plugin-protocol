// A list of Banjo's tasks, for index.html and for the Home widget. Each folder in artifacts/ has the same
// copy, because a page reads only its own files. Open-WebUI's own tool finds the tasks, as the person who
// looks: this asks no machine and no GitHub, because Banjo keeps the tasks up to date.
(() => {
  const NEEDS_YOU = 'needs-you';
  // `searches` are arguments of search_tasks. It knows kinds of columns, and not the columns: `columns`
  // are their names, in the order in which they show.
  const LISTS = {
    needs_you: {
      searches: [{ tag: NEEDS_YOU }],
      empty: 'Nothing needs you.',
    },
    in_work: {
      searches: [{ status: 'in_progress' }],
      columns: ['In progress', 'In review'],
      empty: 'Nothing is in work.',
    },
    triage: {
      searches: [{ status: 'todo' }, { status: 'waiting' }],
      columns: ['Needs triage', 'Needs info'],
      empty: 'Nothing to triage.',
    },
  };
  const AT_MOST = 50; // tasks that search_tasks gives for one search
  const EVERY = 60000;

  const list = LISTS[document.body.dataset.list];
  const isWidget = location.pathname.endsWith('/widget.html');
  const find = (id) => document.getElementById(id);

  const make = (tag, className, text) => {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = text; // the titles are text of other people
    return element;
  };

  // Each folder can have a column "In progress". Banjo's tasks start with the number of an issue there,
  // such as #12 or OWL-12.
  const isIssue = (task) =>
    task.status !== 'In progress' || /^(#\d+|(?=\w*[a-z])[\w-]*\d[\w-]*) /i.test(task.title);

  const search = async (question) => {
    const found = await openwebui.call('builtin.search_tasks', { ...question, count: AT_MOST });
    if (!Array.isArray(found)) throw new Error(found?.error || 'Open WebUI gave no tasks.');
    return found;
  };

  // The viewer's tasks, then nobody's. Those of other people are not theirs to look after.
  const load = async () => {
    const questions = ['me', 'none'].flatMap((assignee) =>
      list.searches.map((question) => ({ ...question, assignee }))
    );
    const answers = await Promise.all(questions.map(search));
    const tasks = new Map(answers.flat().map((task) => [task.url, task]));
    const shown = [...tasks.values()].filter(
      (task) => !list.columns || (list.columns.includes(task.status) && isIssue(task))
    );
    if (list.columns)
      shown.sort((a, b) => list.columns.indexOf(a.status) - list.columns.indexOf(b.status));
    return { tasks: shown, more: answers.some((answer) => answer.length >= AT_MOST) };
  };

  const row = (task) => {
    const item = make('li', 'task', '');
    const about = [task.status];
    if (isWidget) about.push(task.folder);
    else if (!task.assignee) about.push('unassigned');
    item.append(make('span', 'title', task.title), make('span', 'about', about.join(' · ')));
    if (list.columns && task.tags.includes(NEEDS_YOU)) item.append(make('span', 'needs', 'needs you'));
    return item;
  };

  const show = ({ tasks, more }) => {
    find('count').textContent = `${tasks.length}${more ? '+' : ''}`;
    find('status').textContent = tasks.length ? '' : list.empty;
    if (isWidget) return find('tasks').replaceChildren(...tasks.map(row));
    const folders = [...new Set(tasks.map((task) => task.folder))];
    find('tasks').replaceChildren(
      ...folders.flatMap((folder) => {
        const rows = make('ul', '', '');
        rows.append(...tasks.filter((task) => task.folder === folder).map(row));
        return [make('h2', '', folder), rows];
      })
    );
  };

  let loading = false;
  const refresh = async () => {
    if (loading || document.hidden) return;
    loading = true;
    try {
      show(await load());
    } catch (error) {
      // Such as "Open this artifact to allow its tools.", until the viewer did. Old tasks would mislead.
      find('count').textContent = '–';
      find('tasks').replaceChildren();
      find('status').textContent = error.message;
    }
    loading = false;
  };

  refresh();
  setInterval(refresh, EVERY);
  document.addEventListener('visibilitychange', refresh);
})();
