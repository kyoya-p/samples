package bstools.model

/**
 * カードマスターデータ定義インターフェース。
 * 名称、属性(色)、系統、BP、コスト、効果テキスト等の基本情報は [data] に定義される。
 */
interface CardDefinition {
    val data: CardData
    val cardNo: String get() = data.cardNo
}
