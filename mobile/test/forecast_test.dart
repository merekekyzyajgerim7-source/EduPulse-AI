import 'package:edupulse_mobile/forecast.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('4 және 5 тең салмақта 4.5 береді', () {
    expect(forecast(4, 5, 50), 4.5);
  });
  test('Жарамды деректер қабылданады', () {
    expect(validate('Математика', 4, 5, 50), isNull);
  });
  test('Бос атау қабылданбайды', () {
    expect(validate(' ', 4, 5, 50), isNotNull);
  });
  test('Ұзын атау қабылданбайды', () {
    expect(validate(List.filled(81, 'а').join(), 4, 5, 50), isNotNull);
  });
  test('Мәтін немесе бос баға қабылданбайды', () {
    expect(validate('Математика', null, 5, 50), isNotNull);
  });
  test('Аралықтан тыс баға қабылданбайды', () {
    expect(validate('Математика', 90, 5, 50), isNotNull);
  });
  test('Нөлдік салмақ қабылданбайды', () {
    expect(validate('Математика', 4, 5, 0), isNotNull);
  });
  test('Сценарийді сақтау форматы нәтиженің мәнін сақтайды', () {
    const row = Scenario('Математика', 4, 5, 50);
    expect(Scenario.fromJson(row.toJson()).result, row.result);
  });
  test('Десктоп экспорты сценарийге айналады', () {
    final rows = decodeDesktopScenarios('''
      {"format":"edupulse-scenarios-v1","scenarios":[
        {"subject":"Математика","first":4,"second":5,"weight":50}
      ]}
    ''');
    expect(rows.single.subject, 'Математика');
    expect(rows.single.result, 4.5);
  });
  test('Импорт қате пішім мен жарамсыз мәндерді қабылдамайды', () {
    for (final input in [
      '{',
      '{}',
      '''
      {"format":"edupulse-scenarios-v1","scenarios":[
        {"subject":"Математика","first":90,"second":5,"weight":50}
      ]}
    '''
    ]) {
      expect(() => decodeDesktopScenarios(input), throwsFormatException);
    }
  });
}
