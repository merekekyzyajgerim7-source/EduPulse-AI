import 'package:flutter/material.dart';
import 'package:edupulse_mobile/main.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('Демо профиль бос атты қабылдамайды', (tester) async {
    await tester.pumpWidget(const EduPulse());
    await tester.tap(find.text('Кіру'));
    await tester.pump();
    expect(find.text('Атыңызды енгізіңіз.'), findsOneWidget);
  });

  testWidgets('Аты енгізілгенде басты бет ашылады', (tester) async {
    await tester.pumpWidget(const EduPulse());
    await tester.enterText(find.byType(TextFormField), 'Айжан');
    await tester.tap(find.text('Кіру'));
    await tester.pumpAndSettle();
    expect(find.text('Сәлем, Айжан!'), findsOneWidget);
  });
}
