import 'package:edupulse_mobile/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  testWidgets('Сценарийді импорттау, өңдеу, іздеу, қайта ашу және өшіру',
      (tester) async {
    SharedPreferences.setMockInitialValues({});
    await tester.binding.setSurfaceSize(const Size(390, 780));
    addTearDown(() => tester.binding.setSurfaceSize(null));

    Future<void> openList() async {
      await tester.pumpWidget(const MaterialApp(home: ScenarioPage()));
      await tester.pumpAndSettle();
    }

    Future<void> importScenario() async {
      await tester.tap(find.byTooltip('EduPulse деректерін импорттау'));
      await tester.pumpAndSettle();
      await tester.enterText(
          find.descendant(
            of: find.byType(AlertDialog),
            matching: find.byType(TextField),
          ),
          '''
        {"format":"edupulse-scenarios-v1","scenarios":[
          {"subject":"Математика","first":4,"second":5,"weight":50}
        ]}
      ''');
      await tester.tap(find.text('Импорттау'));
      await tester.pumpAndSettle();
    }

    await openList();
    await importScenario();
    await importScenario();
    expect(find.text('Математика'), findsOneWidget);

    await tester.tap(find.byType(PopupMenuButton<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Өңдеу'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'Алгебра');
    await tester.tap(find.text('Сақтау'));
    await tester.pumpAndSettle();
    expect(find.text('Алгебра'), findsOneWidget);

    await tester.enterText(find.byType(TextField), 'Физика');
    await tester.pumpAndSettle();
    expect(find.text('Сәйкес сценарий табылмады.'), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
    await openList();
    await tester.tap(find.text('Алгебра'));
    await tester.pumpAndSettle();
    expect(find.text('4.50'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.tap(find.byType(PopupMenuButton<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Өшіру'));
    await tester.pumpAndSettle();
    expect(find.text('Сценарийді өшіру'), findsOneWidget);
    await tester.tap(find.text('Өшіру'));
    await tester.pumpAndSettle();
    expect(find.text('Алгебра'), findsNothing);
  });
}
