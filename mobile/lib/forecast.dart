import 'dart:convert';

List<Scenario> decodeDesktopScenarios(String source) {
  if (source.length > 100000) throw const FormatException('Payload too large');
  final data = jsonDecode(source);
  if (data is! Map<String, dynamic> ||
      data['format'] != 'edupulse-scenarios-v1' ||
      data['scenarios'] is! List) {
    throw const FormatException('Unknown format');
  }
  return (data['scenarios'] as List).map((item) {
    if (item is! Map<String, dynamic> ||
        item['subject'] is! String ||
        item['first'] is! num ||
        item['second'] is! num ||
        item['weight'] is! num) {
      throw const FormatException('Invalid scenario fields');
    }
    final row = Scenario.fromJson(item);
    if (validate(row.subject, row.first, row.second, row.weight) != null) {
      throw const FormatException('Invalid scenario values');
    }
    return row;
  }).toList();
}

String? validate(
    String subject, double? first, double? second, double? weight) {
  if (subject.trim().isEmpty) return 'Пән атауын енгізіңіз.';
  if (subject.trim().length > 80) return 'Пән атауы 80 таңбадан аспауы керек.';
  for (final grade in [first, second]) {
    if (grade == null || !grade.isFinite || grade < 2 || grade > 5) {
      return 'Бағалар 2 мен 5 аралығында болуы керек.';
    }
  }
  if (weight == null || !weight.isFinite || weight <= 0 || weight >= 100) {
    return 'Салмақ 0-ден жоғары және 100-ден төмен болуы керек.';
  }
  return null;
}

double forecast(double first, double second, double weight) =>
    (first * weight + second * (100 - weight)) / 100;

class Scenario {
  const Scenario(this.subject, this.first, this.second, this.weight);
  final String subject;
  final double first, second, weight;

  double get result => forecast(first, second, weight);

  Map<String, Object> toJson() =>
      {'subject': subject, 'first': first, 'second': second, 'weight': weight};

  factory Scenario.fromJson(Map<String, dynamic> json) => Scenario(
        json['subject'] as String,
        (json['first'] as num).toDouble(),
        (json['second'] as num).toDouble(),
        (json['weight'] as num).toDouble(),
      );
}
