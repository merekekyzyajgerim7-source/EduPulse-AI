import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'forecast.dart';

void main() => runApp(const EduPulse());

class EduPulse extends StatelessWidget {
  const EduPulse({super.key});

  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'EduPulse',
        debugShowCheckedModeBanner: false,
        theme: ThemeData(
            colorSchemeSeed: const Color(0xff17624c), useMaterial3: true),
        home: const LoginPage(),
      );
}

class LoginPage extends StatefulWidget {
  const LoginPage({super.key});
  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final name = TextEditingController();
  final form = GlobalKey<FormState>();

  @override
  void dispose() {
    name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('EduPulse')),
        body: Form(
          key: form,
          child: ListView(padding: const EdgeInsets.all(24), children: [
            Text('Демо профиль',
                style: Theme.of(context).textTheme.headlineMedium),
            const Text('Оқу болжамын ашу үшін атыңызды енгізіңіз.'),
            TextFormField(
              controller: name,
              decoration: const InputDecoration(labelText: 'Атыңыз'),
              validator: (value) =>
                  (value ?? '').trim().isEmpty ? 'Атыңызды енгізіңіз.' : null,
            ),
            const SizedBox(height: 16),
            FilledButton(
              onPressed: () {
                if (form.currentState!.validate()) {
                  Navigator.of(context).push(MaterialPageRoute(
                    builder: (_) => HomePage(name: name.text.trim()),
                  ));
                }
              },
              child: const Text('Кіру'),
            ),
          ]),
        ),
      );
}

class HomePage extends StatelessWidget {
  const HomePage({super.key, required this.name});
  final String name;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Басты бет')),
        body: ListView(padding: const EdgeInsets.all(24), children: [
          Text('Сәлем, $name!',
              style: Theme.of(context).textTheme.headlineMedium),
          const Text('Пән бойынша болжамды қорытынды бағаны есептеңіз.'),
          const SizedBox(height: 16),
          FilledButton(
            onPressed: () => Navigator.of(context)
                .push(MaterialPageRoute(builder: (_) => const ScenarioPage())),
            child: const Text('Оқу сценарийлері'),
          ),
          TextButton(
              onPressed: () => Navigator.of(context).pop(),
              child: const Text('Шығу')),
        ]),
      );
}

class ScenarioPage extends StatefulWidget {
  const ScenarioPage({super.key});
  @override
  State<ScenarioPage> createState() => _ScenarioPageState();
}

class _ScenarioPageState extends State<ScenarioPage> {
  static const storageKey = 'edupulse_scenarios';
  final rows = <Scenario>[];
  String query = '';
  bool alphabetic = false;
  bool loading = true;
  bool writing = false;
  String? loadError;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final storage = await SharedPreferences.getInstance();
      final raw = storage.getString(storageKey) ?? '[]';
      final loaded = (jsonDecode(raw) as List)
          .map((item) => Scenario.fromJson(item as Map<String, dynamic>))
          .toList();
      if (mounted)
        setState(() {
          rows.addAll(loaded);
          loading = false;
        });
    } catch (_) {
      if (mounted)
        setState(() {
          loadError = 'Сақталған деректерді оқу мүмкін болмады.';
          loading = false;
        });
    }
  }

  Future<void> save(List<Scenario> next, String message) async {
    setState(() => writing = true);
    try {
      final storage = await SharedPreferences.getInstance();
      final ok = await storage.setString(
          storageKey, jsonEncode(next.map((row) => row.toJson()).toList()));
      if (!ok) throw StateError('Write failed');
      if (!mounted) return;
      setState(() => rows
        ..clear()
        ..addAll(next));
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(message)));
    } catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Деректер сақталмады.')));
    } finally {
      if (mounted) setState(() => writing = false);
    }
  }

  Future<void> edit([Scenario? current]) async {
    final updated =
        await Navigator.of(context).push<Scenario>(MaterialPageRoute(
      builder: (_) => EditorPage(current: current),
    ));
    if (!mounted || updated == null) return;
    final next = [...rows];
    if (current == null) {
      next.add(updated);
    } else {
      next[next.indexOf(current)] = updated;
    }
    await save(
        next, current == null ? 'Сценарий қосылды.' : 'Сценарий жаңартылды.');
  }

  Future<void> remove(Scenario row) async {
    final confirmed = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
              title: const Text('Сценарийді өшіру'),
              content: Text('«${row.subject}» сценарийін өшіресіз бе?'),
              actions: [
                TextButton(
                    onPressed: () => Navigator.pop(context, false),
                    child: const Text('Бас тарту')),
                FilledButton(
                    onPressed: () => Navigator.pop(context, true),
                    child: const Text('Өшіру')),
              ],
            ));
    if (mounted && confirmed == true) {
      await save(
          rows.where((item) => item != row).toList(), 'Сценарий өшірілді.');
    }
  }

  Future<void> importDesktop() async {
    final input = await showDialog<String>(
      context: context,
      builder: (_) => const DesktopImportDialog(),
    );
    if (!mounted || input == null) return;
    late final List<Scenario> incoming;
    try {
      incoming = decodeDesktopScenarios(input);
    } on FormatException {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
            content: Text('EduPulse экспортының пішімі немесе бағалары қате.')),
      );
      return;
    }
    final fingerprints = rows.map((row) => jsonEncode(row.toJson())).toSet();
    final added = incoming
        .where((row) => fingerprints.add(jsonEncode(row.toJson())))
        .toList();
    if (added.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Импорттауға жаңа сценарий жоқ.')),
      );
      return;
    }
    await save(
        [...rows, ...added], 'Импортталған сценарий саны: ${added.length}.');
  }

  @override
  Widget build(BuildContext context) {
    final visible = rows
        .where((row) => row.subject.toLowerCase().contains(query.toLowerCase()))
        .toList();
    if (alphabetic)
      visible.sort(
          (a, b) => a.subject.toLowerCase().compareTo(b.subject.toLowerCase()));
    return Scaffold(
      appBar: AppBar(title: const Text('Оқу сценарийлері'), actions: [
        IconButton(
          tooltip: 'EduPulse деректерін импорттау',
          onPressed:
              loading || writing || loadError != null ? null : importDesktop,
          icon: const Icon(Icons.file_download_outlined),
        ),
        IconButton(
          tooltip: 'Атауы бойынша сұрыптау',
          onPressed: () => setState(() => alphabetic = !alphabetic),
          icon: Icon(alphabetic ? Icons.sort_by_alpha : Icons.sort),
        ),
      ]),
      floatingActionButton: loading || writing || loadError != null
          ? null
          : FloatingActionButton.extended(
              onPressed: () => edit(),
              label: const Text('Сценарий қосу'),
              icon: const Icon(Icons.add),
            ),
      body: loading
          ? const Center(child: CircularProgressIndicator())
          : loadError != null
              ? Center(child: Text(loadError!))
              : ListView(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 88),
                  children: [
                      TextField(
                        decoration: const InputDecoration(
                            labelText: 'Пән атауы бойынша іздеу',
                            prefixIcon: Icon(Icons.search)),
                        onChanged: (value) =>
                            setState(() => query = value.trim()),
                      ),
                      if (visible.isEmpty)
                        Padding(
                          padding: const EdgeInsets.all(16),
                          child: Text(query.isEmpty
                              ? 'Сценарийлер әлі қосылған жоқ.'
                              : 'Сәйкес сценарий табылмады.'),
                        ),
                      for (final row in visible)
                        Card(
                            child: ListTile(
                          title: Text(row.subject),
                          subtitle:
                              Text('Болжам: ${row.result.toStringAsFixed(2)}'),
                          onTap: () => Navigator.of(context).push(
                              MaterialPageRoute(
                                  builder: (_) => ResultPage(row: row))),
                          trailing: PopupMenuButton<String>(
                            enabled: !writing,
                            onSelected: (value) {
                              if (value == 'edit') {
                                edit(row);
                              } else {
                                remove(row);
                              }
                            },
                            itemBuilder: (_) => const [
                              PopupMenuItem(
                                  value: 'edit', child: Text('Өңдеу')),
                              PopupMenuItem(
                                  value: 'delete', child: Text('Өшіру')),
                            ],
                          ),
                        )),
                    ]),
    );
  }
}

class DesktopImportDialog extends StatefulWidget {
  const DesktopImportDialog({super.key});

  @override
  State<DesktopImportDialog> createState() => _DesktopImportDialogState();
}

class _DesktopImportDialogState extends State<DesktopImportDialog> {
  final input = TextEditingController();

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('EduPulse деректерін импорттау'),
        content: SingleChildScrollView(
            child: TextField(
          controller: input,
          minLines: 3,
          maxLines: 5,
          decoration:
              const InputDecoration(labelText: 'Компьютерден көшірілген JSON'),
        )),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Бас тарту')),
          FilledButton(
              onPressed: () => Navigator.pop(context, input.text),
              child: const Text('Импорттау')),
        ],
      );
}

class EditorPage extends StatefulWidget {
  const EditorPage({super.key, this.current});
  final Scenario? current;
  @override
  State<EditorPage> createState() => _EditorPageState();
}

class _EditorPageState extends State<EditorPage> {
  late final subject = TextEditingController(text: widget.current?.subject);
  late final first =
      TextEditingController(text: widget.current?.first.toString());
  late final second =
      TextEditingController(text: widget.current?.second.toString());
  late final weight =
      TextEditingController(text: (widget.current?.weight ?? 50).toString());
  String? error;

  @override
  void dispose() {
    for (final controller in [subject, first, second, weight]) {
      controller.dispose();
    }
    super.dispose();
  }

  void submit() {
    final a = double.tryParse(first.text.replaceAll(',', '.'));
    final b = double.tryParse(second.text.replaceAll(',', '.'));
    final w = double.tryParse(weight.text.replaceAll(',', '.'));
    final issue = validate(subject.text, a, b, w);
    if (issue != null) {
      setState(() => error = issue);
      return;
    }
    Navigator.pop(context, Scenario(subject.text.trim(), a!, b!, w!));
  }

  Widget number(TextEditingController controller, String label) => TextField(
        controller: controller,
        keyboardType: const TextInputType.numberWithOptions(decimal: true),
        decoration: InputDecoration(labelText: label),
      );

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(
            title: Text(
                widget.current == null ? 'Жаңа сценарий' : 'Сценарийді өңдеу')),
        body: ListView(padding: const EdgeInsets.all(24), children: [
          TextField(
              controller: subject,
              decoration: const InputDecoration(labelText: 'Пән атауы')),
          number(first, 'Бірінші баға (2–5)'),
          number(second, 'Екінші баға (2–5)'),
          number(weight, 'Бірінші бағаның салмағы (%)'),
          const Text(
              'Екінші бағаның салмағы 100%-дан бірінші салмақты алу арқылы есептеледі.'),
          if (error != null)
            Text(error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error)),
          const SizedBox(height: 16),
          FilledButton(onPressed: submit, child: const Text('Сақтау')),
        ]),
      );
}

class ResultPage extends StatelessWidget {
  const ResultPage({super.key, required this.row});
  final Scenario row;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Болжам нәтижесі')),
        body: ListView(padding: const EdgeInsets.all(24), children: [
          Text(row.subject, style: Theme.of(context).textTheme.headlineMedium),
          Text(row.result.toStringAsFixed(2),
              style: Theme.of(context).textTheme.displayMedium),
          Text(
              '(${row.first} × ${row.weight} + ${row.second} × ${100 - row.weight}) / 100'),
        ]),
      );
}
